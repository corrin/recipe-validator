"""How long each step of a recipe keeps the cook busy, from HD-EPIC.

HD-EPIC (Perrett et al., CVPR 2025) filmed 9 people cooking 69 recipes in their own kitchens and
timed every recipe step twice: its prep (finding and getting things ready for it) and the step
itself. Annotations: CC BY-NC 4.0, https://github.com/hd-epic/hd-epic-annotations.

A step's time is the average prep + step time of the K most similar HD-EPIC steps (by meaning,
with an off-the-shelf sentence embedding), times one scale fitted so that over HD-EPIC's own
recipes, each predicted from the others, the median error is zero: neither optimistic nor
pessimistic.

HD-EPIC's recipes say what's done to an ingredient in the method ("sweat one chopped onion");
many recipes say it in the ingredient list ("1 red onion, diced") and then just "combine". So
before matching, Qwen reads which ingredients each step first uses and what the recipe asks
the cook to do to them, and each ingredient that needs work becomes a step of its own.
"""

import json
import os
from functools import cache as once
from typing import Literal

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
K = 10  # our choice; 5 and 20 score about the same (bias 0 s, typical error about a third)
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
def steps() -> pd.DataFrame:
    """Each HD-EPIC recipe step, with its mean seconds over the cooks who did it."""
    return (
        captures()
        .groupby(["recipe", "step"], as_index=False)
        .agg(text=("text", "first"), seconds=("seconds", "mean"))
    )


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


def _nearest(q: np.ndarray, among: np.ndarray) -> np.ndarray:
    """Mean seconds of the K steps (of those in `among`) most like each row of q."""
    idx = np.argsort(-(q @ _embedded()[among].T), axis=1)[:, :K]
    return steps().seconds.to_numpy()[among][idx].mean(axis=1)


@once
def left_out() -> pd.DataFrame:
    """Each HD-EPIC capture's real total and our unscaled guess from the other recipes."""
    s, truth = steps(), captures().groupby(["recipe", "capture"]).seconds.sum()
    guess = {
        r: _nearest(_embedded()[s.recipe == r], (s.recipe != r).to_numpy()).sum()
        for r in s.recipe.unique()
    }
    return pd.DataFrame({"truth": truth, "guess": truth.index.get_level_values(0).map(guess)})


@once
def scale() -> float:
    d = left_out()
    return float(np.median(d.truth / d.guess))


def seconds(texts: list[str]) -> np.ndarray:
    """How long each of these recipe steps keeps the cook busy, prep included."""
    return _nearest(embed(texts), np.ones(len(steps()), bool)) * scale()


Work = Literal[
    "wash", "peel", "cut", "grate", "press", "juice", "crush", "measure", "open", "drain"
]


class Use(BaseModel):
    food: str
    quote: str = Field(description="the recipe's own words that say what is done to it")
    work: list[Work] = Field(description="what the cook does to it, in order; [] if nothing")


class StepUses(BaseModel):
    step: int
    uses: list[Use] = Field(description="ingredients this step uses for the first time")


class Uses(BaseModel):
    steps: list[StepUses]


PROMPT = """For each step of this recipe, list the ingredients it uses for the first time and
what the home cook does to each to get it ready: wash, peel, cut (chop, dice, slice, mince,
halve, trim), grate (zest), press (garlic press), juice (squeeze), crush (pound, mash),
measure (spoon, weigh, pour out an amount), open (a tin, jar or packet), drain.

Only what the recipe asks the cook to do, in a step or in the ingredient list. Not how the food
is bought: "minced beef", "pre-chopped garlic", "salmon fillets, pin bones and skin removed",
"tinned chopped tomatoes", "grated mozzarella" bought grated are [] (or ["open"] for a tin or
packet, ["measure"] for an amount). "1 red onion, diced" is ["peel", "cut"]; "3 garlic cloves,
pressed" is ["peel", "press"]; "1 tbsp lemon zest" is ["grate"] and "2 tbsp lemon juice" is
["cut", "juice"]; "2 tbsp olive oil" is ["measure"]; "salt and pepper to taste" is [].
Something prepared in an earlier step and added now isn't listed again. Quote the recipe's
words that say what is done."""

SAY = {"cut": "chop", "juice": "juice"}


def ingredient_steps(recipe: dict) -> list[list[str]]:
    """For each method step, the ingredient steps that must come first, as HD-EPIC would write
    them: 'Peel and press 3 garlic cloves'. Measuring alone isn't a step of its own."""
    text = "\n".join(
        [
            recipe["title"],
            "",
            "Ingredients:",
            *recipe["lines"],
            "",
            "Steps:",
            *(f"{i}: {s['text']}" for i, s in enumerate(recipe["steps"])),
        ]
    )
    uses = ask_json(MODEL, PROMPT, text, json.dumps(Uses.model_json_schema()))["steps"]
    out = [[] for _ in recipe["steps"]]
    for st in uses:
        for u in st["uses"]:
            if set(u["work"]) - {"measure", "open"} and 0 <= st["step"] < len(out):
                verbs = " and ".join(SAY.get(w, w) for w in u["work"] if w != "measure")
                out[st["step"]].append(f"{verbs.capitalize()} {u['quote']}")
    return out


def timed(recipe: dict) -> dict:
    """The recipe as the robot cook does it: each ingredient's prep as a step before the method
    step that first uses it, and every step's hands_min from HD-EPIC."""
    before = ingredient_steps(recipe)
    texts = [t for pre, s in zip(before, recipe["steps"], strict=True) for t in (*pre, s["text"])]
    mins = iter(seconds(texts) / 60)
    out, at = [], {}
    for i, (pre, s) in enumerate(zip(before, recipe["steps"], strict=True)):
        mine = []
        for t in pre:
            mine.append(len(out))
            out.append({"text": t, "hands_min": next(mins), "wait_min": 0, "needs": []})
        at[i] = len(out)
        out.append(
            s
            | {
                "hands_min": next(mins),
                "needs": [at[j] for j in s.get("needs", []) if j in at] + mine,
            }
        )
    return recipe | {"steps": out}
