import json
import subprocess

import pytest


def cook(**scenario) -> dict:
    run = subprocess.run(
        ["node", "src/recipe_validator/cook/kt.mjs"],
        input=json.dumps(scenario),
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(run.stdout)


# RecipeTin Eats, oven baked chicken breast: 220 °C (not fan), 18 min, to 75 °C inside, for
# breasts about 15 mm thick. https://www.recipetineats.com/oven-baked-chicken-breast/
@pytest.mark.parametrize("minutes, safe", [(18, True), (8, False)])
def test_recipetin_baked_chicken_breast(minutes, safe):
    result = cook(food="chicken", method="oven", temp_c=220, max_min=minutes, thickness_mm=15)
    assert result["safe"] is safe


def test_thick_breast_is_undercooked_at_the_recipes_time():
    # The failure thickness catches: a 35 mm breast isn't safe after the recipe's 18 minutes.
    result = cook(food="chicken", method="oven", temp_c=220, max_min=18, thickness_mm=35)
    assert result["safe"] is False
