"""How long it takes to get each ingredient ready, from EPIC-KITCHENS-100.

EPIC-KITCHENS-100 (Damen et al.) is 100 hours of head-camera video of 37 people cooking in their
own kitchens, with every action narrated and timestamped. Annotations: CC BY-NC 4.0,
https://github.com/epic-kitchens/epic-kitchens-100-annotations.

"3 cloves garlic, peeled and pressed" is a whole job for the cook: fetch the garlic from where it
is kept, get out a knife and the press, peel and press each clove, put the pressed garlic in a
bowl, bin the skins, put the rest of the garlic back and the tools in the sink. We time each of
those steps separately wherever someone in EPIC did it, which gives far more examples than
waiting for one person to do the whole job in one go, and lets the work scale with how many
there are while fetching and clearing up don't. Every step starts when the cook finished their
previous action, so walking to the fridge or bin is counted (up to WALK_S, beyond which they
were standing about).

EPIC's own vocabulary turns recipe words into its classes: "dice" and "chop" are `cut`, "juice"
is `squeeze`, "red onion" is `onion`.
"""

import ast
import io
import re
from collections import defaultdict
from dataclasses import dataclass
from functools import cache as once

import httpx
import pandas as pd

from recipe_validator.cache import cache

# pinned, so the timings don't move under us
COMMIT = "ea8b40457a400c3fffa1c7f406ef3dc169cc2522"
URL = f"https://raw.githubusercontent.com/epic-kitchens/epic-kitchens-100-annotations/{COMMIT}/"

# our choices, not measurements
GAP_S = 90  # a longer pause with a food means the cook has moved on to something else
WALK_S = 10  # a longer gap before a step is standing about, not getting there
CHAIN_S = 5  # actions this close together are one movement (open fridge, take, close)
FOLLOW_S = 30  # the result is put down within this long of the work, or it isn't part of it
BLOCK_S = 15  # longer between two cuts means the cutting stopped and started again
MIN_N = 5  # fewer examples of a food than this and we use every food instead

STORES = ("fridge", "freezer", "cupboard", "drawer", "shelf", "bag", "package", "box", "jar")
PUTS = ("put", "insert", "pour", "slide", "scoop")
# what the cook needs out for each kind of work
TOOLS = {
    "cut": ("knife", "board:chopping"),
    "peel": ("knife",),
    "press": ("presser",),
    "grate": ("grater",),
    "squeeze": ("juicer",),
    "wash": ("colander",),
}
# moving things about rather than working on the food
HANDLING = {
    "take",
    "put",
    "insert",
    "open",
    "close",
    "move",
    "hold",
    "check",
    "look",
    "throw",
    "turn-on",
    "turn-off",
    "turn",
    "adjust",
    "search",
    "wait",
    "finish",
    "remove",
    "lift",
    "slide",
    "scoop",
    "apply",
    "shake",
    "touch",
    "unroll",
    "wrap",
    "transition",
}
NOT_A_WHOLE_ONE = re.compile(r"piece|bit|slice|half|halves|peel|skin|end|chunk|scrap")
WASTE = re.compile(r"peel|skin|end|scrap|stalk|stem|rind|shell|seed|core")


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
    d["nouns"] = d.all_noun_classes.map(lambda s: frozenset(ast.literal_eval(s)))
    d["verb"] = d.verb_class.map(_read("EPIC_100_verb_classes.csv").set_index("id").key)
    d = d.sort_values(["video_id", "start"]).reset_index(drop=True)
    d["prev_stop"] = d.groupby("video_id").stop.shift().fillna(d.start)
    return d


@once
def _videos() -> dict[str, list]:
    """Each video's actions as plain tuples, which are much faster to walk than DataFrame rows."""
    a = actions()
    cols = ["start", "stop", "prev_stop", "verb", "nouns", "narration"]
    return {v: list(g[cols].itertuples(index=False)) for v, g in a.groupby("video_id")}


def _classes(name: str) -> tuple[dict[str, int], dict[str, str]]:
    c = _read(name)
    words = {w: k for k, ws in zip(c.key, c.instances, strict=True) for w in ast.literal_eval(ws)}
    return dict(zip(c.key, c.id, strict=True)), words


@once
def nouns() -> tuple[dict[str, int], dict[str, str]]:
    """EPIC noun class key -> id, and every word in a class -> its key ('onion:red' -> 'onion')."""
    return _classes("EPIC_100_noun_classes_v2.csv")


@once
def verbs() -> dict[str, str]:
    """Every word in an EPIC verb class -> its key ('dice' -> 'cut', 'juice' -> 'squeeze')."""
    return _classes("EPIC_100_verb_classes.csv")[1]


def noun(name: str) -> str | None:
    """The EPIC class of a food as a recipe names it: 'red onion' -> 'onion'; None if none."""
    words = nouns()[1]
    w = [re.sub(r"(oes|es|s)$", lambda m: "o" if m[0] == "oes" else "", x) for x in name.split()]
    for k in (name, ":".join(reversed(w)), " ".join(w), w[-1], *w):
        if k in words:
            return words[k]
    return None


def verb(word: str) -> str | None:
    return verbs().get(word.lower())


@dataclass
class Timing:
    n: int  # how many examples in the dataset
    q25: float  # seconds
    median: float
    q75: float
    of: str  # whose examples: e.g. 'onion', or 'any food' when there were too few onions

    def __mul__(self, k: float) -> "Timing":
        return Timing(self.n, self.q25 * k, self.median * k, self.q75 * k, self.of)


def _timing(xs: list[float], of: str) -> Timing | None:
    if not xs:
        return None
    q = pd.Series(xs).quantile([0.25, 0.5, 0.75])
    return Timing(len(xs), *(round(float(x), 1) for x in q), of)


def _chain(rows: list, i: int, ok, step: int) -> int:
    """From row i, the furthest row (going by step) reached through rows that pass ok, each
    within CHAIN_S of the one before."""
    j = i
    while 0 <= j + step < len(rows):
        a, b = sorted((j, j + step))
        if rows[b].start - rows[a].stop > CHAIN_S or not ok(rows[j + step]):
            break
        j += step
    return j


def _span(rows: list, a: int, b: int) -> float:
    """Seconds from when the cook finished what they did before row a to the end of row b."""
    walk = min(max(rows[a].start - rows[a].prev_stop, 0), WALK_S)
    return walk + max(r.stop for r in rows[a : b + 1]) - rows[a].start


def _episodes(food: int):
    """Per video, runs of actions with this food; yields the video's rows and the run (indexes)."""
    for rows in _videos().values():
        on = [i for i, r in enumerate(rows) if food in r.nouns]
        if not on:
            continue
        run = [on[0]]
        for i in on[1:]:
            if rows[i].start - rows[run[-1]].stop > GAP_S:
                yield rows, run
                run = []
            run.append(i)
        yield rows, run


@once
def _food_steps(food_key: str) -> dict:
    """Every time someone in EPIC fetched this food, worked on it, put the result down or put
    the rest away: seconds, by step."""
    ids = nouns()[0]
    food, stores = ids[food_key], {ids[k]: k for k in STORES}

    def at_store(r):
        return bool(r.nouns & stores.keys()) or r.verb in ("open", "close")

    out = defaultdict(list)
    for rows, run in _episodes(food):
        first = run[0]
        if rows[first].verb == "take":  # fetched: the store opened before, closed after
            a, b = _chain(rows, first, at_store, -1), _chain(rows, first, at_store, +1)
            kept = set().union(*(r.nouns for r in rows[a : b + 1])) & stores.keys()
            for s in kept:
                out[("fetch", stores[s])].append(_span(rows, a, b))
        whole = [
            i
            for i in run
            if rows[i].verb == "take" and not NOT_A_WHOLE_ONE.search(rows[i].narration)
        ]
        units = max(len(whole), 1)
        last_work = None
        for v in {rows[i].verb for i in run} - HANDLING:
            work = [i for i in run if rows[i].verb == v]
            blocks = [[work[0]]]
            for i in work[1:]:
                if rows[i].start - max(rows[j].stop for j in blocks[-1]) > BLOCK_S:
                    blocks.append([])
                blocks[-1].append(i)
            t = sum(max(rows[j].stop for j in b) - rows[b[0]].start for b in blocks)
            out[("work", v)].append(t / units)
            last_work = max(last_work or 0, work[-1])
        if last_work is not None:
            done = max(r.stop for r in rows[: last_work + 1])
            for r in rows[last_work + 1 :]:
                if r.start - done > FOLLOW_S:
                    break
                if food in r.nouns and r.verb in PUTS and not r.nouns & stores.keys():
                    out[("result",)].append(r.stop - done)
                    break
        for i in run:  # the rest back where it came from
            if rows[i].verb in ("put", "insert") and rows[i].nouns & stores.keys():
                a, b = _chain(rows, i, at_store, -1), _chain(rows, i, at_store, +1)
                for s in rows[i].nouns & stores.keys():
                    out[("put away", stores[s])].append(_span(rows, a, b))
    return dict(out)


@once
def _generic_steps() -> dict:
    """Steps that don't depend on the food: getting a tool out, putting it in the sink, and
    binning the peel."""
    ids = nouns()[0]
    tools = {ids[t]: t for ts in TOOLS.values() for t in ts}
    bin_ = {ids["bin"], ids["rubbish"]}

    def opening(r):
        return r.verb in ("open", "close")

    def binning(r):
        return bool(r.nouns & bin_) or r.verb in ("open", "close")

    out = defaultdict(list)
    for rows in _videos().values():
        for i, r in enumerate(rows):
            hit = [tools[n] for n in r.nouns if n in tools]
            if hit and r.verb == "take":
                a, b = _chain(rows, i, opening, -1), _chain(rows, i, opening, +1)
                if a < i or "drawer" in r.narration or "cupboard" in r.narration:  # put away
                    out[("get out", hit[0])].append(_span(rows, a, b))
                    out[("get out", "any tool")].append(_span(rows, a, b))
            elif hit and r.verb in ("put", "insert") and "sink" in r.narration:
                out[("into the sink", hit[0])].append(_span(rows, i, i))
                out[("into the sink", "any tool")].append(_span(rows, i, i))
            elif (
                r.verb in ("throw", "insert", "put")
                and r.nouns & bin_
                and WASTE.search(r.narration)
            ):
                a, b = _chain(rows, i, binning, -1), _chain(rows, i, binning, +1)
                out[("bin the waste",)].append(_span(rows, a, b))
    return dict(out)


FOODS = (
    "vegetables",
    "fruits and nuts",
    "meat and substitute",
    "spices and herbs and sauces",
    "baked goods and grains",
    "dairy and eggs",
)


@once
def _any_food_steps() -> dict:
    """Food steps pooled over every food in EPIC, for a food with too few examples of its own."""
    c = _read("EPIC_100_noun_classes_v2.csv")
    out = defaultdict(list)
    for k in c[c.category.isin(FOODS)].key:
        for s, xs in _food_steps(k).items():
            out[s].extend(xs)
    return dict(out)


def step(food_key: str | None, *what: str) -> Timing | None:
    """One step, e.g. step('garlic', 'work', 'peel') or step(None, 'get out', 'knife'): this
    food's examples if there are enough, else every food's."""
    if what[0] in ("get out", "into the sink", "bin the waste"):
        mine = _generic_steps().get(what, [])
        if len(mine) < MIN_N and len(what) > 1:
            return _timing(_generic_steps()[(what[0], "any tool")], "any tool")
        return _timing(mine, what[-1] if len(what) > 1 else "any cook")
    mine = _food_steps(food_key).get(what, []) if food_key else []
    if len(mine) >= MIN_N:
        return _timing(mine, food_key)
    return _timing(_any_food_steps().get(what, []), "any food")


def _tool(t: str) -> str:
    return "board" if t == "board:chopping" else t


def prep(ingredients: list[dict]) -> list[dict]:
    """The steps to get a recipe's ingredients ready, in order, each with its Timing.

    Each ingredient (as parse/ gives it) says what whole thing it comes from (`item`, so lemon
    zest and lemon juice share one lemon), where that's kept, what's done to it (`prep`, recipe
    words like 'peel', 'press'), how many whole ones (`units`), whether it leaves waste and
    whether the rest goes back. Tools come out once and go in the sink at the end.
    """
    out, tools_out = [], []

    def add(item, text, t):
        out.append({"item": item, "step": text, "timing": t})

    by_item = defaultdict(list)
    for i in ingredients:
        by_item[i["item"]].append(i)
    for item, ings in by_item.items():
        food, kept = noun(item), ings[0]["kept"]
        add(item, f"fetch from the {kept}", step(food, "fetch", kept))
        for ing in ings:
            for word in ing["prep"]:
                v = verb(word)
                for tool in TOOLS.get(v, ()):
                    if tool not in tools_out:
                        tools_out.append(tool)
                        add(item, f"get out the {_tool(tool)}", step(None, "get out", tool))
                t = step(food, "work", v) if v else None
                n = ing["units"]
                add(item, f"{word} × {n}" if n > 1 else word, t * n if t else None)
            add(item, f"{ing['name']} put down ready", step(food, "result"))
            if ing["waste"]:
                add(item, "bin the waste", step(None, "bin the waste"))
        if any(i["put_back"] for i in ings):
            add(item, f"rest back in the {kept}", step(food, "put away", kept))
    for tool in tools_out:
        add("tools", f"{_tool(tool)} into the sink", step(None, "into the sink", tool))
    return out
