"""Build the Wikibooks training corpus in data/recipes/wikibooks/.

Source: the Hugging Face dataset gossminn/wikibooks-cookbook, a 2024-07-31 scrape of
the Wikibooks Cookbook (CC BY-SA 4.0). The revision is pinned so reruns are
reproducible. Keeps recipes whose method applies heat and states both a time and a
temperature or heat level, and tags each with the cooking methods it exercises.

Run from the repo root:  uv run python scripts/fetch_wikibooks.py
"""

from __future__ import annotations

import json
import re
import sys
import urllib.request
from pathlib import Path

REVISION = "49fb73ea07d2a1380c15197db5589934937457ed"
URL = (
    "https://huggingface.co/datasets/gossminn/wikibooks-cookbook/resolve/"
    f"{REVISION}/recipes_parsed.json"
)
OUT_DIR = Path(__file__).resolve().parent.parent / "data" / "recipes" / "wikibooks"

STEP_SECTIONS = ("proc", "method", "direc", "prep", "instr", "steps", "cooking")
TIME_RE = re.compile(
    r"\b\d+(?:\s*(?:-|–|to)\s*\d+)?\s*(?:sec(?:ond)?s?|min(?:ute)?s?|h(?:ou)?rs?|h)\b", re.I
)
TEMP_RE = re.compile(
    r"\d{2,3}\s*°\s*[FC]\b|\d{2,3}\s*degrees|gas mark \d"
    r"|\b(?:low|medium(?:[- ](?:low|high))?|high)[- ]heat\b|\b(?:moderate|hot|slow) oven\b",
    re.I,
)
METHODS = {
    "bake": r"\bbak(?:e|ed|ing)\b",
    "roast": r"\broast(?:ed|ing)?\b",
    "fry": r"\b(?:deep[- ])?fr(?:y|ied|ying)\b",
    "saute": r"\bsaut[ée]",
    "sear": r"\bsear(?:ed|ing)?\b",
    "grill": r"\bgrill(?:ed|ing)?\b|\bbarbecue",
    "broil": r"\bbroil(?:ed|ing)?\b",
    "simmer": r"\bsimmer(?:ed|ing)?\b",
    "boil": r"\bboil(?:ed|ing)?\b",
    "braise": r"\bbrais(?:e|ed|ing)\b",
    "poach": r"\bpoach(?:ed|ing)?\b",
    "steam": r"\bsteam(?:ed|ing)?\b",
    "toast": r"\btoast(?:ed|ing)?\b",
}
METHOD_RES = {name: re.compile(p, re.I) for name, p in METHODS.items()}
HEAT_METHODS = set(METHODS)


def download() -> list[dict]:
    print(f"downloading {URL}", file=sys.stderr)
    with urllib.request.urlopen(URL, timeout=120) as resp:
        return json.load(resp)


def is_step(line: dict) -> bool:
    section = (line.get("section") or "").lower()
    return line["line_type"] == "ol" or section.startswith(STEP_SECTIONS)


def convert(raw: dict) -> dict | None:
    rd = raw["recipe_data"]
    lines = rd["text_lines"]
    steps = [ln["text"] for ln in lines if is_step(ln)]
    ingredients = [
        ln["text"]
        for ln in lines
        if ln["line_type"] == "ul" and (ln.get("section") or "").lower().startswith("ingred")
    ]
    method_text = " ".join(steps)
    methods = sorted(m for m, rx in METHOD_RES.items() if rx.search(method_text))
    if not (steps and ingredients and methods):
        return None
    if not (TIME_RE.search(method_text) and TEMP_RE.search(method_text)):
        return None
    if not HEAT_METHODS.intersection(methods):
        return None
    info = rd.get("infobox") or {}
    category = (info.get("category") or "").removeprefix("/wiki/Category:")
    if category.startswith("/w/index.php"):  # red link to a missing category page
        category = re.sub(r".*title=Category:([^&]+).*", r"\1", category)
    notes = [
        ln["text"]
        for ln in lines
        if ln["line_type"] == "ul" and not (ln.get("section") or "").lower().startswith("ingred")
    ]
    return {
        "id": "wikibooks/" + Path(raw["filename"]).stem,
        "title": rd["title"],
        "url": rd["url"],
        "category": category.replace("_", " ") or None,
        "servings": info.get("servings"),
        "stated_time": info.get("time"),
        "ingredients": ingredients,
        "steps": steps,
        "notes": notes,
        "methods": methods,
        "temperatures": sorted(set(TEMP_RE.findall(method_text))),
        "license": "CC BY-SA 4.0",
    }


def main() -> None:
    raw = download()
    recipes = [r for r in (convert(x) for x in raw) if r]
    recipes.sort(key=lambda r: r["id"])
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUT_DIR / "recipes.jsonl", "w", encoding="utf-8") as f:
        for r in recipes:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"kept {len(recipes)} of {len(raw)} recipes -> {OUT_DIR / 'recipes.jsonl'}")


if __name__ == "__main__":
    main()
