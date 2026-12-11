"""Nutrition per serving and how filling it is, from USDA FoodData Central.

How filling: energy density (kcal per gram). At the same calories, lower energy density
fills more (Rolls; CDC, "Low-Energy-Dense Foods and Weight Management", 2005: very low
< 0.6, low 0.6–1.5, medium 1.5–4, high > 4 kcal/g). Protein and fibre also add fullness.
"""

import os

import httpx

from recipe_validator.cache import cache
from recipe_validator.parse.qwen import ask_json

FDC = "https://api.nal.usda.gov/fdc/v1/foods/search"
NUTRIENTS = {
    "kcal": (1008, 2048, 2047),
    "protein_g": (1003,),
    "fat_g": (1004,),
    "carbs_g": (1005,),
    "fibre_g": (1079,),
    "sodium_mg": (1093,),
}
MODEL = "qwen3.8-flash"
PICK = 'Which USDA food is this recipe ingredient? Reply as JSON: {"index": n}'
DENSITY = [(0.6, "very low"), (1.5, "low"), (4.0, "medium"), (float("inf"), "high")]


@cache.memoize(tag="fdc")
def search(query: str) -> list[dict]:
    reply = httpx.get(
        FDC,
        params={"query": query, "dataType": "Foundation,SR Legacy", "pageSize": 10},
        headers={"X-Api-Key": os.environ.get("FDC_API_KEY", "proxy-injected")},
    )
    return reply.raise_for_status().json()["foods"]


def lookup(ingredient: str, query: str) -> dict:
    """The best of USDA's top ten matches, picked by Qwen: description, nutrients per 100 g."""
    foods = search(query)
    options = "\n".join(f"{n}: {f['description']}" for n, f in enumerate(foods))
    pick = ask_json(MODEL, PICK, f"Ingredient: {ingredient}\n{options}").get("index", 0)
    food = foods[pick if 0 <= pick < len(foods) else 0]
    values = {n["nutrientId"]: n.get("value", 0) for n in food["foodNutrients"]}
    per100 = {k: next((values[i] for i in ids if i in values), 0) for k, ids in NUTRIENTS.items()}
    return {"fdc": f"{food['description']} (FDC {food['fdcId']})", **per100}


def nutrition(recipe: dict) -> dict:
    rows = [
        {"ingredient": i["name"], "grams": i["grams"], **lookup(i["name"], i["fdc_query"])}
        for i in recipe["ingredients"]
    ]
    servings = recipe["servings"]
    per = {k: sum(r[k] * r["grams"] / 100 for r in rows) / servings for k in NUTRIENTS}
    grams = sum(r["grams"] for r in rows) / servings
    density = per["kcal"] / grams
    return {
        "ingredients": rows,
        "per_serving": per,
        "grams_per_serving": grams,
        "kcal_per_g": density,
        "density": next(n for x, n in DENSITY if density < x),
    }
