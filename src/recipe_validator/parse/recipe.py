"""Read one recipe page into ingredients and steps the checkers can run, using Qwen.

recipe-scrapers pulls the recipe out of the page; Qwen fills in the Recipe schema below.
Anything the recipe doesn't say, Qwen estimates and lists under "guessed", so reports can
show it.
"""

import gzip
import json
import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field
from recipe_scrapers import scrape_html

from recipe_validator.parse.qwen import ask_json

MODEL = os.environ.get("QWEN_PARSE_MODEL", "qwen4-max")
GUESSED = Field(description="names of the fields above that the recipe doesn't state")


class Ingredient(BaseModel):
    name: str = Field(description="short name, unique within the recipe")
    grams: float = Field(description="total weight as bought")
    fdc_query: str = Field(description="a USDA FoodData Central search for it, raw")
    sim_food: str | None = Field(
        description="the closest simulator food if this is heated and is one of them, else null"
    )
    target_doneness: str | None = Field(
        description="for a simulator food: the doneness this recipe aims for, one label from "
        "that food's ladder; if the recipe doesn't say, what a good cook would aim for here"
    )
    pieces: int = Field(
        description="separate pieces that go into the heat after cutting: a diced onion is "
        "about 100, a pint of cherry tomatoes about 20, four fillets 4"
    )
    piece_grams: float = Field(description="one piece; pieces × piece_grams ≈ grams")
    piece_thickness_mm: float = Field(description="thinnest dimension of one piece")
    item: str = Field(
        description="the food's plain name, singular, without its variety, cut or pack, "
        "shared by ingredients from the same one: 'lemon' for both lemon zest and lemon juice; "
        "'olive oil', 'garlic', 'parsley', 'salmon', 'pepper'"
    )
    kept: Literal["fridge", "freezer", "cupboard"] = Field(
        description="where a home kitchen keeps it (pantry, fruit bowl and spice rack: cupboard)"
    )
    prep: list[str] = Field(
        description="what the recipe has the cook do to it before it's used (nothing it "
        "doesn't ask for), in order, one plain verb each: "
        "pressed garlic ['peel', 'press'], diced onion ['peel', 'dice'], lemon zest ['grate'], "
        "lemon juice ['cut', 'squeeze'], skinned fillet ['skin'], washed ['wash'], "
        "measured oil or salt ['measure']; [] if it goes in as it comes"
    )
    units: int = Field(
        description="how many times that prep is done, one whole one at a time: 3 for three "
        "garlic cloves, 1 onion, 4 fillets; for small things done together (cherry tomatoes "
        "washed, herbs chopped) how many handfuls; 1 for a measured liquid or powder"
    )
    waste: bool = Field(description="the prep leaves peel, skin, ends or stalks to bin")
    put_back: bool = Field(description="some of what was bought goes back where it's kept")
    guessed: list[str] = GUESSED


class Step(BaseModel):
    text: str = Field(description="a few words")
    hands_min: float = Field(
        description="minutes of the cook's attention for this step itself, not for getting "
        "its ingredients out and ready (that is timed separately)"
    )
    wait_min: float = Field(description="minutes it then heats or rests unattended (shortest)")
    wait_max_min: float | None = Field(description="longest the recipe allows, if a range")
    appliance: str | None = Field(description='"oven", "burner" or null')
    temp_c: float | None = Field(description="appliance temperature, °C")
    cooks: list[str] = Field(description="names of ingredients heated in this step")
    uses: list[str] = Field(description="names of ingredients this step is the first to use")
    needs: list[int] = Field(description="indexes (from 0) of steps that must finish first")
    guessed: list[str] = GUESSED


class Recipe(BaseModel):
    servings: int
    ingredients: list[Ingredient]
    steps: list[Step] = Field(
        description="in order; preheating an oven is its own step, waiting while it heats"
    )


PROMPT = (
    "Turn this recipe into JSON for a cooking simulator, following it as written. "
    "Where it doesn't say, estimate. Simulator foods: "
)


def read(page: Path, url: str) -> dict:
    """recipe-scrapers' view of the page: what Qwen is given, and what a report quotes."""
    html = gzip.decompress(page.read_bytes()).decode()
    r = scrape_html(html, org_url=url, supported_only=False)
    return {
        "title": r.title(),
        "yields": r.yields(),
        "total_time": r.total_time(),
        "ingredients": r.ingredients(),
        "instructions": r.instructions(),
    }


def parse(page: Path, url: str, sim_foods: dict[str, dict]) -> dict:
    r = read(page, url)
    text = "\n".join(
        [r["title"], f"Yield: {r['yields']}", "", *r["ingredients"], "", r["instructions"]]
    )
    foods = "; ".join(
        f"{k} ({v['name']}; doneness ladder: {' < '.join(v['ladder'])})"
        for k, v in sim_foods.items()
    )
    schema = json.dumps(Recipe.model_json_schema())
    recipe = Recipe.model_validate(ask_json(MODEL, PROMPT + foods, text, schema)).model_dump()
    return recipe | {"title": r["title"], "stated_total_min": r["total_time"]}
