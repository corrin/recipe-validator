"""How long kitchen tasks take, from EPIC-KITCHENS-100.

EPIC-KITCHENS-100 (Damen et al.) is 100 hours of head-camera video of 37 people cooking in their
own kitchens, with every action narrated and timestamped. Annotations: CC BY-NC 4.0,
https://github.com/epic-kitchens/epic-kitchens-100-annotations.

A task here is a run of actions on one kind of food (an EPIC noun class), which ends when the cook
leaves that food alone for longer than GAP_S. Its time is from first touching the food to the end
of the last action of the task (so frying the onion afterwards doesn't count), and includes the
reaching, putting down and sweeping aside between the narrated actions.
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
GAP_S = 90  # our choice: a longer pause on a food means the cook moved on to something else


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
    n: int  # how many times someone in the dataset did this
    q25: float  # seconds
    median: float
    q75: float


@once
def episodes(noun: str) -> list[dict]:
    """Runs of actions on one noun class: start, and each action's verb class and end (s)."""
    cls = noun_classes()[noun]
    on = actions()[actions().nouns.map(lambda ns: cls in ns)]
    out = []
    for video, g in on.groupby("video_id"):
        run = []
        for r in g.itertuples():
            if run and r.start - run[-1].stop > GAP_S:
                out.append(_episode(video, run))
                run = []
            run.append(r)
        out.append(_episode(video, run))
    return out


def _episode(video: str, run: list) -> dict:
    return {"video": video, "start": run[0].start, "acts": [(r.verb_key, r.stop) for r in run]}


def task(noun: str, verbs: set[str]) -> Timing | None:
    """How long it takes to do all of `verbs` (EPIC verb class keys, e.g. {'peel', 'cut'}) to
    `noun`, over every time someone in the dataset did; None if nobody did."""
    spans = pd.Series(
        [
            max(stop for v, stop in e["acts"] if v in verbs) - e["start"]
            for e in episodes(noun)
            if verbs <= {v for v, _ in e["acts"]}
        ]
    )
    if spans.empty:
        return None
    q = spans.quantile([0.25, 0.5, 0.75])
    return Timing(len(spans), *(round(float(x)) for x in q))
