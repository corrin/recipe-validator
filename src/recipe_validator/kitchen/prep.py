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

Amounts count too. HD-EPIC also narrates what the hands do, second by second, so each step's
time splits into handling the ingredients it works by hand (peeling, chopping, cracking: the
narrated actions that name them) and the rest (fetching the board, the knife, the pan). The
rest goes by verbs, as above; the handling goes by pieces, at the seconds per piece of the K
steps that handled the most similar ingredient the most similar way: so 12 eggs take 12 eggs'
handling, the board is fetched once, and a mushroom slices faster than an onion. Qwen says
which ingredients a step works and what one piece weighs, the same way
for HD-EPIC's steps (whose cooks weighed what they used) and ours (grams from our parse).
On HD-EPIC this takes the typical error from 32% to 29% (40 under,
40 over); with each recipe in one paragraph it's 31%, with a bias of -24 s.
"""

import hashlib
import io
import json
import os
import re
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
NARRATIONS = (
    f"https://raw.githubusercontent.com/hd-epic/hd-epic-annotations/{COMMIT}"
    "/narrations-and-action-segments/HD_EPIC_Narrations.pkl"
)
# a pickle can run code when loaded: only this exact file is
NARRATIONS_SHA256 = "4b4aebaaa5a37da4dd780e8800000a34616c10dc69a148ddf255e9e519063212"
# cloud sessions can reach Hugging Face's CDN but not its newer Xet storage host
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")


@cache.memoize(tag="hd-epic")
def _recipes_json() -> str:
    return httpx.get(RECIPES, timeout=120).raise_for_status().text


@cache.memoize(tag="hd-epic")
def _narrations_pkl() -> bytes:
    return httpx.get(NARRATIONS, timeout=300).raise_for_status().content


@once
def narrations() -> pd.DataFrame:
    """HD-EPIC's narrated actions: video, start, end and the nouns they name."""
    data = _narrations_pkl()
    if hashlib.sha256(data).hexdigest() != NARRATIONS_SHA256:
        raise ValueError("HD-EPIC narrations aren't the pinned file")
    n = pd.read_pickle(io.BytesIO(data))
    return n[["video_id", "start_timestamp", "end_timestamp", "nouns"]]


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
tomatoes, grated cheese) isn't worked. Name them exactly as the ingredient list does, each with
the grams of one piece as the cook handles it, one at a time: an egg 50, a garlic clove 5, an
onion 150, a mushroom 20. A bunch of herbs or a block of cheese is one piece, and so are
small things handled all together (rice, lentils, chickpeas, peas, nuts, berries rinsed in a
sieve or tipped in): give their whole weight."""


def worked(texts: list[str], grams: dict[str, float]) -> list[dict[str, float]]:
    """For each step, the ingredients it has the cook work by hand and how many pieces of each
    (which ones, and what a piece weighs: Qwen)."""
    if not texts or not grams:
        return [{} for _ in texts]
    names = sorted(grams)
    item = {
        "type": "object",
        "properties": {
            "name": {"type": "string", "enum": names},
            "piece_grams": {"type": "number"},
        },
        "required": ["name", "piece_grams"],
        "additionalProperties": False,
    }
    schema = {
        "type": "object",
        "properties": {"steps": {"type": "array", "items": {"type": "array", "items": item}}},
        "required": ["steps"],
        "additionalProperties": False,
    }
    text = "\n".join(
        ["Ingredients:", *names, "", "Steps:", *(f"{i}: {t}" for i, t in enumerate(texts))]
    )
    reply = ask_json(MODEL, WORKED, text, json.dumps(schema))["steps"]
    reply = (reply + [[]] * len(texts))[: len(texts)]
    return [
        {
            x["name"]: max(1.0, grams[x["name"]] / x["piece_grams"])
            if x["piece_grams"] > 0
            else 1.0
            for x in step
            if grams.get(x["name"])
        }
        for step in reply
    ]


def _stem(word: str) -> str:
    return re.sub(r"(oes|es|s)$", lambda m: "o" if m.group(1) == "oes" else "", word)


_NOT_FOOD = {"fresh", "large", "small", "medium", "red", "green", "white", "black", "chopped"}
_NOT_FOOD |= {"sliced", "dried", "ground"}


def _words(text: str) -> set[str]:
    return {_stem(w) for w in re.findall(r"[a-z]+", text.lower()) if len(w) > 2} - _NOT_FOOD


def _handling(recipe: dict, step: str, names: list[str]) -> float:
    """Seconds, averaged over HD-EPIC's cooks, of the step's narrated actions that name one
    of these ingredients."""
    food = set().union(*map(_words, names)) if names else set()
    if not food:
        return 0.0
    n, per_cook = narrations(), []
    for c in recipe["captures"]:
        acts = []
        for seg in c["prep_times"].get(step, []) + c["step_times"].get(step, []):
            x = n[
                (n.video_id == seg["video"])
                & (n.end_timestamp > seg["start"])
                & (n.start_timestamp < seg["end"])
            ]
            acts += [
                {
                    "start": max(a.start_timestamp, seg["start"]),
                    "end": min(a.end_timestamp, seg["end"]),
                }
                for a in x.itertuples()
                if any(w in _words(noun) for noun in a.nouns for w in food)
            ]
        per_cook.append(_union(acts))
    return float(np.mean(per_cook))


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
    """Each HD-EPIC recipe step, with its mean seconds over the cooks who did it, its verbs,
    the pieces it works by hand, and how many of its seconds went on handling them."""
    s = (
        captures()
        .groupby(["recipe", "step"], as_index=False, sort=False)
        .agg(text=("text", "first"), seconds=("seconds", "mean"))
    )
    recipes, work, hand = json.loads(_recipes_json()), [], []
    for r, g in s.groupby("recipe", sort=False):
        grams = _hd_grams(recipes[r]["captures"][0]["ingredients"])
        for step, w in zip(g.step, worked(g.text.tolist(), grams), strict=True):
            work.append(w)
            hand.append(_handling(recipes[r], step, list(w)))
    s["worked"], s["verbs"] = work, verbs(s.text.tolist())
    s["pieces"] = [sum(w.values()) for w in work]
    s["hand"] = np.minimum(hand, s.seconds)
    return s.assign(rest=s.seconds - s.hand)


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


def _handled(texts: list[str], worked: list[dict]) -> list[str]:
    """What's handled in a step, for matching: each ingredient worked, then the step."""
    return [f"{', '.join(w)}: {t}" for t, w in zip(texts, worked, strict=True)]


@once
def _handled_embedded() -> np.ndarray:
    s = steps()
    return embed(_handled(s.text.tolist(), s.worked.tolist()))


def _guess(texts: list[str], worked: list[dict], among: np.ndarray) -> np.ndarray:
    """The rest of the K steps (of those in `among`) most like each text, per verb, times the
    text's verbs: so a paragraph with five things to do counts five, however the writer split
    the method. Plus, for each ingredient it works by hand, the handling per piece of the K
    steps that handled the most similar ingredient in the most similar way, times its pieces:
    so 12 eggs count 12, and a mushroom isn't an onion."""
    s = steps()[among]
    near = np.argsort(-(embed(texts) @ _embedded()[among].T), axis=1)[:, :K]
    rest = (s.rest / s.verbs).to_numpy()[near].mean(axis=1) * verbs(texts)
    handles = (s.pieces > 0).to_numpy()
    per_piece = (s.hand / s.pieces.where(handles, 1)).to_numpy()
    asks = [({n: p}, t) for t, w in zip(texts, worked, strict=True) for n, p in w.items()]
    hand = np.zeros(len(texts))
    if asks:
        sim = (
            embed(_handled([t for _, t in asks], [w for w, _ in asks]))
            @ _handled_embedded()[among].T
        )
        near = np.argsort(-np.where(handles, sim, -np.inf), axis=1)[:, :K]
        rates = iter(per_piece[near].mean(axis=1))
        for i, w in enumerate(worked):
            hand[i] = sum(p * next(rates) for p in w.values())
    return rest + hand


def _sum(worked) -> dict[str, float]:
    total = {}
    for w in worked:
        for n, p in w.items():
            total[n] = total.get(n, 0) + p
    return total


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
        worked = [_sum(g.worked.iloc[i : i + merge]) for i in parts]
        guess[r] = _guess(texts, worked, (s.recipe != r).to_numpy()).sum()
    return pd.DataFrame({"truth": truth, "guess": truth.index.get_level_values(0).map(guess)})


@once
def scale() -> float:
    d = left_out()
    return float(np.median(d.truth / d.guess))


def seconds(texts: list[str], worked: list[dict[str, float]]) -> np.ndarray:
    """How long each of these recipe steps keeps the cook busy, prep included, given the pieces
    of each ingredient it works by hand."""
    return _guess(texts, worked, np.ones(len(steps()), bool)) * scale()


class Paragraph(BaseModel):
    text: str = Field(
        description="the paragraph, with the prep the ingredient list asks for written in where "
        "each ingredient is first used; '' if it isn't something the cook does now"
    )
    wait_min: float = Field(
        description="minutes in this paragraph the food then cooks, bakes, chills, rests, "
        "marinates or heats up unattended, added up (shortest the recipe gives); 0 if none. "
        "Not the time to bring a liquid to the boil: give that liquid in boil_ml instead"
    )
    boil_ml: float = Field(
        description="ml of water, stock or other liquid this paragraph brings to the boil from "
        "cold (as much as the recipe says, or would need: a pot for pasta, water to cover 12 "
        "eggs); 0 if none"
    )
    boil_from_c: float = Field(description="its temperature first: tap 15, fridge 4, room 22")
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
paragraph (preheating, simmering, baking, chilling, marinating, resting), added up. Bringing
a liquid to the boil isn't counted in the wait: say how much liquid instead, and it's timed on
the hob."""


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


def _boil(paragraph: dict) -> float:
    """Minutes it takes to bring the paragraph's liquid to the boil (Kitchen Table)."""
    from recipe_validator.cook.simulate import boil_minutes

    return boil_minutes(paragraph.get("boil_ml") or 0, paragraph.get("boil_from_c", 15))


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
        | {
            "hands_min": float(m),
            "wait_min": paras[i]["wait_min"] + _boil(paras[i]),
            "needs": [at[j] for j in paras[i]["needs"] if j in at and j < i],
        }
        for i, m in zip(keep, mins, strict=True)
    ]
    return recipe | {"steps": steps}
