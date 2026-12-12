"""Run every stage on one recipe and print a report.

    uv run python -m recipe_validator.check pages/fish-seafood/<page>.html.gz

The path is relative to the data repo, ../recipe-validator-data.
"""

import json
import sys
from pathlib import Path

from recipe_validator.cook.simulate import cook, sim_foods
from recipe_validator.kitchen.prep import timed
from recipe_validator.kitchen.schedule import schedule
from recipe_validator.parse.recipe import parse
from recipe_validator.taste.nutrition import nutrition

DATA = Path(__file__).parents[3] / "recipe-validator-data"


NOT_IN_RECIPES = {"fdc_query", "sim_food"}  # never stated, so always "guessed"


def guessed(item: dict) -> str:
    return ", ".join(g for g in item["guessed"] if g not in NOT_IN_RECIPES)


def fmt(minutes: float | None) -> str:
    return "–" if minutes is None else f"{minutes:g} min"


def outer(w: dict | None) -> str:
    if not w:
        return "–"
    past = (
        f"{w['past_pct']:.0f} % past it ({w['past_mm']:.1f} mm)"
        if w["past_pct"] is not None
        else "–"
    )
    water = f"{100 * w['water_outer']:.0f} %" if w["water_outer"] is not None else "–"
    surface = f"{w['surface_c']:.0f} °C" if w["surface_c"] is not None else "–"
    return f"{surface}, {past}, {water}"


def report(file: str) -> str:
    row = next(
        r for line in (DATA / "index.jsonl").open() if (r := json.loads(line))["file"] == file
    )
    recipe = parse(DATA / file, row["url"], sim_foods())
    out = [f"# {recipe['title']}", f"{row['publisher']}: {row['url']}", "", "## Parsed", ""]
    out += [
        "| Ingredient | g | Simulated as | Pieces | g each | mm thick | Guessed |",
        "|---|---|---|---|---|---|---|",
    ]
    for i in recipe["ingredients"]:
        out.append(
            f"| {i['name']} | {i['grams']:g} | {i.get('sim_food') or ''} | {i['pieces']} "
            f"| {i['piece_grams']:g} | {i['piece_thickness_mm']:g} | {guessed(i)} |"
        )

    out += [
        "",
        "## When each ingredient is at its best (Kitchen Table)",
        "",
        "| Ingredient | Scenario | Target | Best from | Past it at | Recipe gives | "
        "At recipe's longest time | Verdict | When the centre is ready: surface, "
        "past target, water left in outer 2 mm |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in cook(recipe):
        lo, hi = r["recipe_min"]
        out.append(
            f"| {r['ingredient']} | {r['scenario']} | {r['target']} "
            f"| {fmt(r['best_from'])} | {fmt(r['best_until'])} "
            f"| {lo:g}–{hi:g} min | {r['at_recipe_time']} | {r['verdict']} "
            f"| {outer(r['when_ready'])} |"
        )

    steps = schedule(timed(recipe))
    total = max(s["end"] for s in steps)
    busy = sum(s["hands_free"] - s["start"] for s in steps)
    first_wait = min(
        (s["hands_free"] for s in steps if s["end"] > s["hands_free"] and s["start"] > 0),
        default=total,
    )
    out += [
        "",
        "## Time and motion (one cook; each step's time from HD-EPIC, prep included)",
        "",
        "| Clock (min) | Step | Cook busy | Then cooking or resting until |",
        "|---|---|---|---|",
    ]
    for s in steps:
        until = f"{s['end']:.1f}" if s["end"] > s["hands_free"] else ""
        out.append(
            f"| {s['start']:.1f} – {s['hands_free']:.1f} | {s['text']} "
            f"| {(s['hands_free'] - s['start']) * 60:.0f} s | {until} |"
        )
    out += [
        "",
        f"Start to finish: {total:.0f} min (recipe says {recipe['stated_total_min']} min). "
        f"Prep, until the first thing goes in to cook: {first_wait:.0f} min (recipe says "
        f"{recipe.get('stated_prep_min')} min). Cook busy {busy:.0f} min. Each step's time is "
        f"typically about a third out either way.",
    ]

    n = nutrition(recipe)
    p = n["per_serving"]
    out += [
        "",
        f"## Per serving (1 of {recipe['servings']})",
        "",
        f"{p['kcal']:.0f} kcal, {p['protein_g']:.0f} g protein, {p['fat_g']:.0f} g fat, "
        f"{p['carbs_g']:.0f} g carbohydrate, {p['fibre_g']:.1f} g fibre, "
        f"{p['sodium_mg']:.0f} mg sodium, in {n['grams_per_serving']:.0f} g.",
        f"Energy density {n['kcal_per_g']:.2f} kcal/g: {n['density']}.",
        "",
        "| Ingredient | g | USDA match |",
        "|---|---|---|",
    ]
    out += [f"| {r['ingredient']} | {r['grams']:g} | {r['fdc']} |" for r in n["ingredients"]]
    return "\n".join(out)


if __name__ == "__main__":
    print(report(sys.argv[1]))
