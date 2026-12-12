"""How long each step of a recipe keeps the cook busy, from HD-EPIC.

HD-EPIC (Perrett et al., CVPR 2025) filmed 9 people cooking 69 recipes in their own kitchens and
timed every recipe step twice: its prep (finding and getting things ready for it) and the step
itself. Annotations: CC BY-NC 4.0, https://github.com/hd-epic/hd-epic-annotations.

A step's time is the average prep + step time of the K most similar HD-EPIC steps (by meaning,
with an off-the-shelf sentence embedding), times one scale fitted so that over HD-EPIC's own
recipes, each predicted from the others, the median error is zero: neither optimistic nor
pessimistic.

The scale holds for steps the size HD-EPIC times, which are each recipe's own method paragraphs,
so we time the writer's paragraphs, not finer steps. HD-EPIC's recipes say what's done to an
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
    needs: list[int] = Field(description="earlier paragraphs (from 0) that must be finished first")


class Method(BaseModel):
    paragraphs: list[Paragraph] = Field(description="one for each paragraph, in order")


PROMPT = """You rewrite a recipe's method, paragraph by paragraph, so that each paragraph says
everything the home cook does in it. Keep each paragraph and its wording; one out for each
one in.

Many recipes put prep in the ingredient list ("1 red onion, diced") and then the method just
says "add the onion". Write that prep, with its amount, into the paragraph where the
ingredient is first used: "combine the parsley, zest, lemon juice, garlic and oil" becomes
"chop 1/2 cup parsley, grate 1 tbsp lemon zest, juice the lemon for 2 tbsp, peel and press 3
garlic cloves, and combine them with 3 tbsp olive oil". If the method already says to do it,
don't add it again. If an ingredient has to be made first and the recipe doesn't say how
("6 hard-cooked eggs", "2 cups cooked rice"), write the making in too.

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
    out = ask_json(MODEL, PROMPT, text, json.dumps(Method.model_json_schema()))["paragraphs"]
    return out[: len(recipe["paragraphs"])]


def timed(recipe: dict) -> dict:
    """The recipe as the robot cook does it, a step per method paragraph as its writer wrote
    it (the size of step HD-EPIC times), each with hands_min from HD-EPIC."""
    paras = method(recipe)
    keep = [i for i, p in enumerate(paras) if p["text"].strip()]
    at = {i: n for n, i in enumerate(keep)}
    mins = seconds([paras[i]["text"] for i in keep]) / 60
    steps = [
        paras[i]
        | {"hands_min": float(m), "needs": [at[j] for j in paras[i]["needs"] if j in at and j < i]}
        for i, m in zip(keep, mins, strict=True)
    ]
    return recipe | {"steps": steps}
