"""When each ingredient is at its best, per oven scenario, using Kitchen Table (kt.mjs).

The recipe (via parse/) names a target doneness for each ingredient on its food's ladder (from
Kitchen Table), unless the ladder marks the rung tasters prefer, which is used instead. Kitchen
Table cooks the piece and samples its doneness every 30 s; we report the window in which the
piece is at that target, beside the time the recipe gives.
"""

import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from recipe_validator.cache import cache

KT = Path(__file__).with_name("kt.mjs")
REPO = Path(__file__).parents[3]
# The user's own ovens (Kitchen Table's OVENS); the oven runs at the recipe's temperature.
BOSCH = {"model": "bosch_hba63s451a"}
APO = {"model": "anova_apo2"}
SCENARIOS = {
    "Bosch, 3D hot air, preheated": {"oven": BOSCH | {"mode": "hotair_3d"}},
    "Bosch, conventional, cold start": {
        "oven": BOSCH | {"mode": "conventional"},
        "cold_start": True,
    },
    "APO, convection, preheated": {"oven": APO | {"mode": "convection"}},
    "APO, convection, 100% steam (upper bound above 100 °C)": {
        "oven": APO | {"mode": "convection", "humidity": 1}
    },
}
# Doneness ladders Kitchen Table judges by browning rather than temperature or firmness, so it
# doesn't list them per cell (Piece.doneness), least cooked first. The rest come from Kitchen Table.
LADDERS = {
    "bacon": ["raw", "soft, chewy", "crisp", "very crisp", "burnt"],
    "toast": ["untoasted", "lightly toasted", "golden toast", "dark toast", "burnt"],
}


def kt_version() -> str:
    """The Kitchen Table commit, so a physics change is never answered from the cache."""
    out = subprocess.run(
        ["git", "-C", "vendor/kitchen-table", "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
        cwd=REPO,
    )
    return out.stdout.strip()


def run(scenario: str) -> dict:
    return _run(scenario, kt_version())


@cache.memoize(tag="kt")
def _run(scenario: str, version: str) -> dict:
    out = subprocess.run(
        ["node", KT], input=scenario, capture_output=True, text=True, check=True, cwd=REPO
    )
    return json.loads(out.stdout)


@cache.memoize(tag="kt")
def _sim_foods(version: str) -> dict:
    js = (
        f"const {{ FOODS }} = await import('{REPO}/vendor/kitchen-table/js/sim/foods.js');"
        f"const {{ Piece }} = await import('{REPO}/vendor/kitchen-table/js/sim/piece.js');"
        "const out = {};"
        "for (const [k, v] of Object.entries(FOODS)) {"
        "  let ladder = null, best = null;"
        "  try { const p = Piece.create(k); ladder = p.rungLabels(); best = p.bestRung(); }"
        "  catch {}"
        "  out[k] = { name: v.name, kind: v.done || v.kind, ladder, best };"
        "}"
        "console.log(JSON.stringify(out));"
    )
    return json.loads(subprocess.check_output(["node", "--input-type=module", "-e", js], text=True))


def boil_minutes(liquid_ml: float, start_c: float) -> float:
    """Minutes to bring this much water (or stock) to the boil in a pot on one zone of the Miele
    KM 7678 hob at full power, from Kitchen Table."""
    if liquid_ml <= 0:
        return 0.0
    scenario = {"method": "heat", "liquid_kg": round(liquid_ml / 1000, 2), "start_c": start_c}
    return run(json.dumps(scenario, sort_keys=True))["minutes"]


def sim_foods() -> dict[str, dict]:
    """Kitchen Table's foods that have a doneness ladder: id -> name, ladder (least cooked first;
    veg can also fall apart, 'collapsed') and the rung tasters prefer, where a source gives one."""
    foods = {}
    for k, f in _sim_foods(kt_version()).items():
        ladder = f["ladder"] or LADDERS.get(f["kind"])
        if ladder:
            extra = ["collapsed"] if f["kind"] == "veg" else []
            foods[k] = {"name": f["name"], "ladder": ladder + extra, "best": f["best"]}
    return foods


def window(timeline: list[dict], ladder: list[str], target: str) -> tuple:
    """Minutes when the piece first reaches the target, and when it goes past it."""
    goal = ladder.index(target)
    rank = [
        (s["min"], ladder.index(s["doneness"]) if s["doneness"] in ladder else -1) for s in timeline
    ]
    reached = next((m for m, r in rank if r >= goal), None)
    past = next((m for m, r in rank if r > goal), None)
    return reached, past


def outside(sample: dict, target: str) -> dict:
    """The rest of the piece at the moment its centre reaches the target: surface temperature,
    how much of it has gone past the target (mass share, and as a layer that deep, mm), and the
    share of its water the outer 2 mm still holds."""
    prof = sample.get("profile") or []
    labels = [r["label"] for r in prof]
    # nothing to go past on the ladder's last rung
    if target not in labels or labels[-1] == target:
        return {
            "surface_c": sample["surfaceT"],
            "past_pct": None,
            "past_mm": None,
            "water_outer": sample["water_outer_2mm"],
        }
    i = labels.index(target)
    return {
        "surface_c": sample["surfaceT"],
        "past_pct": 100 * sum(r["frac"] for r in prof[i + 1 :]),
        "past_mm": prof[i]["beyond_mm"],
        "water_outer": sample["water_outer_2mm"],
    }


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
                "method": "oven",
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
        # where tasting says which doneness is best, aim for that rather than the recipe's wording
        sim = foods[food["sim_food"]]
        ladder, target = sim["ladder"], sim["best"] or food["target_doneness"]
        reached, past = window(result["timeline"], ladder, target)
        at = {s["min"]: s["doneness"] for s in result["timeline"]}
        ready = next((s for s in result["timeline"] if s["min"] == reached), None)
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
                "when_ready": ready and outside(ready, target),
            }
        )
    return rows
