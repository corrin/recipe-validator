"""How long kitchen tasks take, from EPIC-KITCHENS-100.

EPIC-KITCHENS-100 (Damen et al.) is 100 hours of head-camera video of 37 people cooking in their
own kitchens, with every action narrated and timestamped. Annotations: CC BY-NC 4.0,
https://github.com/epic-kitchens/epic-kitchens-100-annotations.

A recipe's "garlic, peeled and pressed" is a whole task for the cook: find the garlic, bring it to
the bench, peel and press it, put the pressed garlic in a small bowl, bin the skin and put the rest
and the tools away. So that is what we count. A task starts when the cook finishes whatever they
were doing before (so the walk to the fridge or pantry is in it), takes in the opening of stores
just before the food is first touched, and runs on while the cook is still handling that food, its
peel, its store or the tools for it. It counts only if the food was fetched from a store, every
verb was done to it, and something was put down after the work.
"""

import ast
import io
from dataclasses import dataclass
from functools import cache as once

import httpx
import pandas as pd

from recipe_validator.cache import cache

# pinned, so the timings don't move under us
COMMIT = "ea8b40457a400c3fffa1c7f406ef3dc169cc2522"
URL = f"https://raw.githubusercontent.com/epic-kitchens/epic-kitchens-100-annotations/{COMMIT}/"
GAP_S = 90  # our choice: a longer pause means the cook moved on to something else
FETCH_S = 30  # our choice: store actions this close before touching the food are the fetch
STRAY = 8  # our choice: this many unrelated actions in a row end the task
# where food is kept, and the verbs that leave something somewhere (EPIC class keys)
STORES = (
    "fridge",
    "freezer",
    "cupboard",
    "drawer",
    "shelf",
    "bag",
    "package",
    "box",
    "container",
    "basket",
    "jar",
)
PUTS = {"put", "insert", "move", "pour"}


@cache.memoize(tag="epic")
def _csv(name: str) -> str:
    return httpx.get(URL + name, timeout=120).raise_for_status().text


def _read(name: str) -> pd.DataFrame:
    return pd.read_csv(io.StringIO(_csv(name)))


@once
def actions() -> pd.DataFrame:
    """Every narrated action (train and validation splits), with start and end in seconds."""
    d = pd.concat([_read("EPIC_100_train.csv"), _read("EPIC_100_validation.csv")])
    for col in ("start", "stop"):
        d[col] = pd.to_timedelta(d[f"{col}_timestamp"]).dt.total_seconds()
    d["nouns"] = d.all_noun_classes.map(ast.literal_eval)
    verbs = _read("EPIC_100_verb_classes.csv").set_index("id").key
    d["verb_key"] = d.verb_class.map(verbs)
    return d.sort_values(["video_id", "start"])


@once
def noun_classes() -> dict[str, int]:
    """EPIC noun class key -> id, e.g. 'onion' -> its class (which also covers 'red onion')."""
    n = _read("EPIC_100_noun_classes_v2.csv")
    return dict(zip(n.key, n.id, strict=True))


@dataclass
class Timing:
    n: int  # how many whole tasks like this are in the dataset
    q25: float  # seconds
    median: float
    q75: float


def _spans(food: int, verbs: set[str], related: set[int], stores: set[int]):
    for _, g in actions().groupby("video_id"):
        rows = list(g.itertuples())
        i = 0
        while i < len(rows):
            if food not in rows[i].nouns:
                i += 1
                continue
            s = i  # back over the fetch
            while (
                s > 0
                and set(rows[s - 1].nouns) & stores
                and rows[i].start - rows[s - 1].start < FETCH_S
            ):
                s -= 1
            fetched = s < i or (rows[i].verb_key == "take" and set(rows[i].nouns) & stores)
            begin = rows[s - 1].stop if s > 0 else rows[s].start
            j = last = i  # forward over everything to do with this food
            while j + 1 < len(rows) and rows[j + 1].start - rows[last].stop < GAP_S:
                j += 1
                r = rows[j]
                if set(r.nouns) & related or "peel" in r.narration or "skin" in r.narration:
                    last = j
                elif j - last > STRAY:
                    break
            run = rows[s : last + 1]
            work = [k for k, r in enumerate(run) if food in r.nouns and r.verb_key in verbs]
            done = {r.verb_key for r in run if food in r.nouns}
            if fetched and verbs <= done and any(r.verb_key in PUTS for r in run[work[-1] + 1 :]):
                yield run[-1].stop - begin
            i = last + 1


def task(noun: str, verbs: set[str], tools: tuple[str, ...] = ()) -> Timing | None:
    """How long the whole task takes: find `noun` (an EPIC noun class key), do all of `verbs`
    (EPIC verb class keys, e.g. {'peel', 'cut'}) to it with `tools` (noun class keys, e.g.
    'knife'), and put it all away. None if nobody in the dataset did the whole thing."""
    n = noun_classes()
    stores = {n[k] for k in STORES}
    spans = pd.Series(
        list(_spans(n[noun], verbs, {n[noun], *stores, *(n[t] for t in tools)}, stores))
    )
    if spans.empty:
        return None
    q = spans.quantile([0.25, 0.5, 0.75])
    return Timing(len(spans), *(round(float(x)) for x in q))
