"""When each ingredient is at its best, per oven scenario, using Kitchen Table (kt.mjs).

The recipe (via parse/) names a target doneness for each ingredient on its food's ladder
below. Kitchen Table cooks the piece and samples its doneness every 30 s; we report the
window in which the piece is at that target, beside the time the recipe gives.
"""

import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from recipe_validator.cache import cache

KT = Path(__file__).with_name("kt.mjs")
REPO = Path(__file__).parents[3]
SCENARIOS = {
    "preheated oven": {"method": "oven"},
    "cold oven": {"method": "oven", "cold_start": True},
    "100% steam oven": {"method": "oven", "steam": True},
}
# Kitchen Table's doneness labels (Piece.doneness), from least to most cooked.
LADDERS = {
    "fish": [
        "raw, translucent",
        "medium-rare (translucent centre)",
        "medium",
        "cooked through, flakes",
        "dry",
    ],
    "poultry": ["raw", "not yet safe (pink-white centre)", "cooked, juicy", "overcooked, dry"],
    "meat": ["raw / blue", "rare", "medium-rare", "medium", "medium-well", "well done"],
    "veg": ["raw-firm", "crisp-tender", "tender", "very soft", "collapsed"],
    "bacon": ["raw", "soft, chewy", "crisp", "very crisp", "burnt"],
    "toast": ["untoasted", "lightly toasted", "golden toast", "dark toast", "burnt"],
}


@cache.memoize(tag="kt")
def run(scenario: str) -> dict:
    out = subprocess.run(
        ["node", KT], input=scenario, capture_output=True, text=True, check=True, cwd=REPO
    )
    return json.loads(out.stdout)


def sim_foods() -> dict[str, dict]:
    """Kitchen Table's foods that have a doneness ladder: id -> name and ladder."""
    js = (
        f"import('{REPO}/vendor/kitchen-table/js/sim/foods.js').then(({{FOODS}}) => "
        "console.log(JSON.stringify(Object.fromEntries(Object.entries(FOODS)"
        ".map(([k, v]) => [k, [v.name, v.done || v.kind]])))))"
    )
    foods = json.loads(subprocess.check_output(["node", "-e", js], text=True))
    return {
        k: {"name": name, "ladder": LADDERS[kind]}
        for k, (name, kind) in foods.items()
        if kind in LADDERS
    }


def window(timeline: list[dict], ladder: list[str], target: str) -> tuple:
    """Minutes when the piece first reaches the target, and when it goes past it."""
    goal = ladder.index(target)
    rank = [
        (s["min"], ladder.index(s["doneness"]) if s["doneness"] in ladder else -1) for s in timeline
    ]
    reached = next((m for m, r in rank if r >= goal), None)
    past = next((m for m, r in rank if r > goal), None)
    return reached, past


def cook(recipe: dict) -> list[dict]:
    """One row per oven-cooked ingredient and scenario."""
    foods, jobs = sim_foods(), []
    for food in recipe["ingredients"]:
        steps = [
            s
            for s in recipe["steps"]
            if s["appliance"] == "oven" and s.get("temp_c") and food["name"] in s["cooks"]
        ]
        if food.get("sim_food") not in foods or not steps:
            continue
        lo = sum(s["wait_min"] for s in steps)
        hi = sum(s.get("wait_max_min") or s["wait_min"] for s in steps)
        for label, how in SCENARIOS.items():
            scenario = how | {
                "food": food["sim_food"],
                "temp_c": steps[0]["temp_c"],
                "minutes": max(2 * hi, hi + 15),
                "mass_g": food["piece_grams"],
                "thickness_mm": food["piece_thickness_mm"],
            }
            jobs.append((food, label, lo, hi, json.dumps(scenario, sort_keys=True)))
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(run, [j[-1] for j in jobs]))
    rows = []
    for (food, label, lo, hi, _), result in zip(jobs, results, strict=True):
        ladder, target = foods[food["sim_food"]]["ladder"], food["target_doneness"]
        reached, past = window(result["timeline"], ladder, target)
        at = {s["min"]: s["doneness"] for s in result["timeline"]}
        if reached is None or reached > hi:
            verdict = "too short"
        elif past is not None and past <= lo:
            verdict = "too long"
        else:
            verdict = "on target"
        rows.append(
            {
                "ingredient": food["name"],
                "scenario": label,
                "target": target,
                "best_from": reached,
                "best_until": past,
                "recipe_min": (lo, hi),
                "at_recipe_time": at.get(hi),
                "verdict": verdict,
            }
        )
    return rows
