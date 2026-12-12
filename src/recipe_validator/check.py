"""Run every stage on one recipe and print a report.

    uv run python -m recipe_validator.check pages/fish-seafood/<page>.html.gz

The path is relative to the data repo, ../recipe-validator-data.
"""

import json
import sys
from pathlib import Path

from recipe_validator.cook.simulate import cook, sim_foods
from recipe_validator.kitchen.epic import prep
from recipe_validator.kitchen.schedule import schedule, with_prep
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

    ready = prep(recipe["ingredients"])
    out += [
        "",
        "## Getting the ingredients ready (EPIC-KITCHENS-100)",
        "",
        "| Ingredient | Step | Seconds: median (middle half) | Examples | Of |",
        "|---|---|---|---|---|",
    ]
    for p in ready:
        t = p["timing"]
        out.append(
            f"| {p['item']} | {p['step']} | {t.median:.0f} ({t.q25:.0f}–{t.q75:.0f}) | {t.n} "
            f"| {t.of} |"
            if t
            else f"| {p['item']} | {p['step']} | – | 0 | |"
        )
    steps = schedule(with_prep(recipe, ready))
    total, busy = max(s["end"] for s in steps), sum(s["hands_free"] - s["start"] for s in steps)
    out += [
        "",
        "## Time and motion (one cook)",
        "",
        "| Step | Hands from | Hands free | Done | Waited for hands |",
        "|---|---|---|---|---|",
    ]
    for s in steps:
        out.append(
            f"| {s['text']} | {s['start']:g} | {s['hands_free']:g} | {s['end']:g} "
            f"| {s['start'] - s['ready']:g} |"
        )
    out += [
        "",
        f"Start to finish: {total:g} min (recipe says {recipe['stated_total_min']} min). "
        f"Cook busy {busy:g} min, idle {total - busy:g} min.",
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
