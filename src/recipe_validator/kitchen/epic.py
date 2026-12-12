"""How long a cook's actions take, from EPIC-KITCHENS-100.

EPIC-KITCHENS-100 (Damen et al.) is 100 hours of head-camera video of 37 people cooking in their
own kitchens, with every action narrated, timestamped and put in a verb and a noun class ("open
fridge", "peel garlic", "throw onion skin in bin"). Annotations: CC BY-NC 4.0,
https://github.com/epic-kitchens/epic-kitchens-100-annotations.

Narrators split long actions ("cut onion", "continue cutting onion"), so a run of the same verb
and noun is one occurrence. An occurrence takes from the end of the cook's previous action to the
end of the run, so getting there (walking to the fridge, reaching for the knife) is in it.

Work on a food comes in several occurrences (cut, put the knife down, take the onion, cut again),
so where the cook picked the food up we time the work per item: in each video, all the seconds
spent cutting onion over how many times an onion was picked up. Elsewhere ("open fridge") it's
per occurrence.
"""

import io
from functools import cache as once

import httpx
import numpy as np
import pandas as pd

from recipe_validator.cache import cache

# pinned, so the timings don't move under us
COMMIT = "ea8b40457a400c3fffa1c7f406ef3dc169cc2522"
URL = f"https://raw.githubusercontent.com/epic-kitchens/epic-kitchens-100-annotations/{COMMIT}/"
MIN_N = 5  # our choice: fewer examples than this and we widen to the noun's category


@cache.memoize(tag="epic")
def _csv(name: str) -> str:
    return httpx.get(URL + name, timeout=120).raise_for_status().text


def _read(name: str) -> pd.DataFrame:
    return pd.read_csv(io.StringIO(_csv(name)))


@once
def verbs() -> pd.DataFrame:
    return _read("EPIC_100_verb_classes.csv")


@once
def nouns() -> pd.DataFrame:
    return _read("EPIC_100_noun_classes_v2.csv")


@once
def occurrences() -> pd.DataFrame:
    """Every occurrence of an action in EPIC: verb, noun, its noun's category, and seconds."""
    a = pd.concat([_read("EPIC_100_train.csv"), _read("EPIC_100_validation.csv")])
    for col in ("start", "stop"):
        a[col] = pd.to_timedelta(a[f"{col}_timestamp"]).dt.total_seconds()
    a = a.sort_values(["video_id", "start"])
    same = (
        a.video_id.eq(a.video_id.shift())
        & a.verb_class.eq(a.verb_class.shift())
        & a.noun_class.eq(a.noun_class.shift())
    )
    o = a.groupby((~same).cumsum()).agg(
        video=("video_id", "first"),
        verb=("verb_class", "first"),
        noun=("noun_class", "first"),
        start=("start", "min"),
        stop=("stop", "max"),
    )
    o["seconds"] = o.stop - o.groupby("video").stop.shift().clip(upper=o.start)
    o = o.dropna(subset="seconds")
    o["verb"] = o.verb.map(verbs().key)
    o["category"] = o.noun.map(nouns().category)
    o["noun"] = o.noun.map(nouns().key)
    return o


@once
def per_item() -> pd.DataFrame:
    """In each video, seconds on each verb and noun, over how many times that noun was picked up
    (videos where it was)."""
    o = occurrences()
    g = o.groupby(["video", "verb", "noun"])
    d = pd.DataFrame({"seconds": g.seconds.sum(), "category": g.category.first()}).reset_index()
    items = o[o.verb == "take"].groupby(["video", "noun"]).size().rename("items")
    d = d.join(items, on=["video", "noun"], how="inner")
    d["seconds"] /= d["items"]
    return d


def examples(verb: str, noun: str) -> tuple[np.ndarray, str]:
    """Seconds for every time an EPIC cook did this (per item where they picked it up), and
    whose they are: the noun's own, its category's ('vegetables') if there are too few, else
    any noun's."""
    category = nouns().set_index("key").category.get(noun)
    for of, col, value in (
        (noun, "noun", noun),
        (category, "category", category),
        ("anything", None, None),
    ):
        for table in (per_item(), occurrences()):
            rows = table[(table.verb == verb) & ((table[col] == value) if col else True)]
            if len(rows) >= MIN_N:
                return rows.seconds.to_numpy(), of
    return np.array([]), "nothing"


def duration(actions: list[dict], draws: int = 4000, seed: int = 0) -> np.ndarray:
    """Quartiles (s) of doing these actions ({verb, noun, times}) one after another: each
    occurrence drawn from EPIC's examples of it."""
    rng = np.random.default_rng(seed)
    total = np.zeros(draws)
    for a in actions:
        xs, _ = examples(a["verb"], a["noun"])
        if len(xs):
            total += rng.choice(xs, (draws, a["times"])).sum(axis=1)
    return np.quantile(total, [0.25, 0.5, 0.75])
