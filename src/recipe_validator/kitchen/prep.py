"""How long each step of a recipe keeps the cook busy, from HD-EPIC.

HD-EPIC (Perrett et al., CVPR 2025) filmed 9 people cooking 69 recipes in their own kitchens and
timed every recipe step twice: its prep (finding and getting things ready for it) and the step
itself. Annotations: CC BY-NC 4.0, https://github.com/hd-epic/hd-epic-annotations.

A step's time is its number of verbs (spaCy) times the average seconds per verb of the K most
similar HD-EPIC steps (by meaning, with an off-the-shelf sentence embedding), times one scale
fitted so that over HD-EPIC's own recipes, each predicted from the others, the median error is
zero: neither optimistic nor pessimistic. Counting verbs keeps that true however finely a
writer splits the method: with each HD-EPIC recipe joined into one paragraph it's still within
about 15%.

Amounts count too: every G grams of ingredient the cook works by hand in a step (peels, chops,
grates...) counts as one more thing to do, on both sides. Qwen says which ingredients those
are, the same way for HD-EPIC's steps (whose cooks weighed what they used) and ours (grams from
our parse). On HD-EPIC this takes the typical error from 35% to 32%, and with each recipe in one
paragraph the bias from -76 s to -19 s.

We time the writer's own method paragraphs. HD-EPIC's recipes say what's done to an
ingredient in the method ("sweat one chopped onion"); many recipes say it in the ingredient list
("1 red onion, diced") and then just "add the onion". So Qwen first writes that prep into the
paragraph that first uses the ingredient, without adding anything the recipe doesn't ask for.
"""

import json
import os
from functools import cache as once

import httpx
import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from recipe_validator.cache import cache
from recipe_validator.parse.qwen import ask_json
from recipe_validator.parse.recipe import MODEL

# pinned, so the timings don't move under us
COMMIT = "9a47a428a90d83a2fd5d87356afe97bef5649989"
RECIPES = (
    f"https://raw.githubusercontent.com/hd-epic/hd-epic-annotations/{COMMIT}"
    "/high-level/complete_recipes.json"
)
EMBEDDING = "BAAI/bge-small-en-v1.5"
K = 10  # our choice
G = 100  # grams worked by hand that count as one more thing to do: 50-100 fit HD-EPIC best
# cloud sessions can reach Hugging Face's CDN but not its newer Xet storage host
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")


@cache.memoize(tag="hd-epic")
def _recipes_json() -> str:
    return httpx.get(RECIPES, timeout=120).raise_for_status().text


def _union(segments: list[dict]) -> float:
    """Seconds covered by these segments, counting overlaps once."""
    total, end = 0.0, -np.inf
    for s, e in sorted((x["start"], x["end"]) for x in segments):
        if e > end:
            total += e - max(s, end)
            end = e
    return total


@once
def captures() -> pd.DataFrame:
    """Every step of every recorded cook: recipe, capture, step, its text and seconds."""
    rows = [
        {
            "recipe": rid,
            "capture": i,
            "step": sid,
            "text": text,
            "seconds": _union(c["prep_times"].get(sid, []) + c["step_times"].get(sid, [])),
        }
        for rid, r in json.loads(_recipes_json()).items()
        for i, c in enumerate(r["captures"])
        for sid, text in r["steps"].items()
    ]
    return pd.DataFrame(rows)


@once
def _nlp():
    import spacy

    return spacy.load("en_core_web_sm")


def verbs(texts: list[str]) -> np.ndarray:
    """How many things each step has the cook do: its verbs, by spaCy's tagger (at least 1)."""
    return np.array([max(1, sum(t.pos_ == "VERB" for t in d)) for d in _nlp().pipe(texts)])


WORKED = """For each step of this recipe, in order, list the ingredients the cook works by hand
in it, piece by piece: peeling, chopping, slicing, dicing, grating, crushing, cracking, washing,
tearing, crumbling, zesting, juicing, picking leaves, shredding. Not ones only measured, added,
poured, stirred, cooked or served. An ingredient bought ready to use (minced beef, tinned
tomatoes, grated cheese) isn't worked. Name them exactly as the ingredient list does."""


def worked(texts: list[str], grams: dict[str, float]) -> np.ndarray:
    """Grams of ingredient each step has the cook work by hand (which ones: Qwen)."""
    if not texts or not grams:
        return np.zeros(len(texts))
    names = sorted(grams)
    schema = {
        "type": "object",
        "properties": {
            "steps": {
                "type": "array",
                "items": {"type": "array", "items": {"type": "string", "enum": names}},
            }
        },
        "required": ["steps"],
        "additionalProperties": False,
    }
    text = "\n".join(
        ["Ingredients:", *names, "", "Steps:", *(f"{i}: {t}" for i, t in enumerate(texts))]
    )
    reply = ask_json(MODEL, WORKED, text, json.dumps(schema))["steps"]
    reply = (reply + [[]] * len(texts))[: len(texts)]
    return np.array([sum(grams.get(n, 0) for n in set(step)) for step in reply], float)


def _hd_grams(ingredients: dict) -> dict[str, float]:
    """An HD-EPIC recipe's weighed ingredients, in grams (ml taken as grams; spoons and
    unweighed ones left out, being small)."""
    g = {}
    for i in ingredients.values():
        per = {"g": 1, "kg": 1000, "ml": 1}.get(str(i["amount_unit"]).strip().lower())
        try:
            amount = float(i["amount"])
        except ValueError:
            continue
        if per:
            g[i["name"]] = g.get(i["name"], 0) + amount * per
    return g


@once
def steps() -> pd.DataFrame:
    """Each HD-EPIC recipe step, with its mean seconds over the cooks who did it, its verbs and
    the grams it works by hand."""
    s = (
        captures()
        .groupby(["recipe", "step"], as_index=False, sort=False)
        .agg(text=("text", "first"), seconds=("seconds", "mean"))
    )
    recipes = json.loads(_recipes_json())
    grams = {
        r: worked(g.text.tolist(), _hd_grams(recipes[r]["captures"][0]["ingredients"]))
        for r, g in s.groupby("recipe", sort=False)
    }
    s["grams"] = np.concatenate([grams[r] for r in s.recipe.unique()])
    s["verbs"] = verbs(s.text.tolist())
    return s.assign(work=s.verbs + s.grams / G)


@once
def _model():
    from fastembed import TextEmbedding

    return TextEmbedding(EMBEDDING)


def embed(texts: list[str]) -> np.ndarray:
    e = np.array(list(_model().embed(texts)))
    return e / np.linalg.norm(e, axis=1, keepdims=True)


@once
def _embedded() -> np.ndarray:
    return embed(steps().text.tolist())


def _guess(texts: list[str], grams, among: np.ndarray) -> np.ndarray:
    """Seconds per thing to do of the K steps (of those in `among`) most like each text, times
    the text's own things to do (verbs, plus one per G grams worked by hand): so a paragraph
    with five things to do counts five, however the writer split the method, and 12 eggs count
    more than 2."""
    s = steps()[among]
    idx = np.argsort(-(embed(texts) @ _embedded()[among].T), axis=1)[:, :K]
    per_work = (s.seconds.to_numpy() / s.work.to_numpy())[idx].mean(axis=1)
    return per_work * (verbs(texts) + np.asarray(grams, float) / G)


@once
def left_out(merge: int = 1) -> pd.DataFrame:
    """Each HD-EPIC capture's real total, and our unscaled guess from the other recipes, with
    the recipe's steps joined into paragraphs of `merge` steps (to check paragraph size
    doesn't matter)."""
    s, truth = steps(), captures().groupby(["recipe", "capture"]).seconds.sum()
    guess = {}
    for r, g in s.groupby("recipe", sort=False):
        parts = range(0, len(g), merge)
        texts = [" ".join(g.text.iloc[i : i + merge]) for i in parts]
        grams = [g.grams.iloc[i : i + merge].sum() for i in parts]
        guess[r] = _guess(texts, grams, (s.recipe != r).to_numpy()).sum()
    return pd.DataFrame({"truth": truth, "guess": truth.index.get_level_values(0).map(guess)})


@once
def scale() -> float:
    d = left_out()
    return float(np.median(d.truth / d.guess))


def seconds(texts: list[str], grams) -> np.ndarray:
    """How long each of these recipe steps keeps the cook busy, prep included, given the grams
    of ingredient each works by hand."""
    return _guess(texts, grams, np.ones(len(steps()), bool)) * scale()


class Paragraph(BaseModel):
    text: str = Field(
        description="the paragraph, with the prep the ingredient list asks for written in where "
        "each ingredient is first used; '' if it isn't something the cook does now"
    )
    wait_min: float = Field(
        description="minutes in this paragraph the food then cooks, bakes, chills, rests, "
        "marinates or heats up unattended, added up (shortest the recipe gives); 0 if none"
    )
    wait_max_min: float | None = Field(description="the longest the recipe allows, if a range")
    needs: list[int] = Field(
        description="earlier paragraphs of yours (from 0) that must be finished first"
    )


class Method(BaseModel):
    paragraphs: list[Paragraph] = Field(description="in order")


PROMPT = """You rewrite a recipe's method, paragraph by paragraph, so that each paragraph says
everything the home cook does in it. Keep each paragraph's wording.

Many recipes put prep in the ingredient list ("1 red onion, diced") and then the method just
says "add the onion". Write that prep, with its amount, into the paragraph where the
ingredient is first used: "combine the parsley, zest, lemon juice, garlic and oil" becomes
"chop 1/2 cup parsley, grate 1 tbsp lemon zest, juice the lemon for 2 tbsp, peel and press 3
garlic cloves, and combine them with 3 tbsp olive oil". If the method already says to do it,
don't add it again. If an ingredient has to be made first and the recipe doesn't say how
("6 hard-cooked eggs", "2 cups cooked rice"), write the making in too, and count its
unattended time (boiling, cooling) in the wait.

A paragraph can become more than one, in order, where a sensible cook would start part of it
earlier: "Soak the skewers for 30 minutes, then thread the chicken" becomes "Soak the skewers"
(wait 30) and "Thread the chicken", with the soaking needing nothing, so it can be done while
the chicken marinates. Do the same for boiling a pot of water or preheating an oven named in
the middle of a paragraph. And split a paragraph wherever the cook has work to do after one of
its waits: "boil the eggs 10 minutes, cool, then peel and halve them" becomes "boil the eggs"
(wait 10, plus cooling) and "peel and halve the eggs", needing it, so a paragraph's wait always
comes at its end. Otherwise keep one out for each one in.

Only prep the recipe asks the cook to do, not how the food is bought: "salmon fillets, pin
bones and skin removed", "minced beef", "tinned chopped tomatoes", "pre-grated cheese",
"frozen peas" need nothing done.

A heading ("Make the sauce"), a note, a storage or make-ahead tip, or a serving suggestion
isn't something the cook does now: give text ''. Waits are the unattended time in the
paragraph (preheating, simmering, baking, chilling, marinating, resting), added up."""


def method(recipe: dict) -> list[dict]:
    """The writer's own method paragraphs, each saying all the cook does in it (Qwen)."""
    text = "\n".join(
        [
            recipe["title"],
            "",
            "Ingredients:",
            *recipe["lines"],
            "",
            "Method:",
            *(f"{i}: {p}" for i, p in enumerate(recipe["paragraphs"])),
        ]
    )
    return ask_json(MODEL, PROMPT, text, json.dumps(Method.model_json_schema()))["paragraphs"]


def timed(recipe: dict) -> dict:
    """The recipe as the robot cook does it, a step per method paragraph as its writer wrote
    it (the size of step HD-EPIC times), each with hands_min from HD-EPIC."""
    paras = method(recipe)
    keep = [i for i, p in enumerate(paras) if p["text"].strip()]
    at = {i: n for n, i in enumerate(keep)}
    texts = [paras[i]["text"] for i in keep]
    grams = {i["name"]: i["grams"] for i in recipe.get("ingredients", [])}
    mins = seconds(texts, worked(texts, grams)) / 60
    steps = [
        paras[i]
        | {"hands_min": float(m), "needs": [at[j] for j in paras[i]["needs"] if j in at and j < i]}
        for i, m in zip(keep, mins, strict=True)
    ]
    return recipe | {"steps": steps}
