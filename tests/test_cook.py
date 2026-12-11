import json
import subprocess

import pytest


@pytest.mark.parametrize("minutes, safe", [(18, True), (8, False)])
def test_recipetin_baked_chicken_breast(minutes, safe):
    # RecipeTin Eats, oven baked chicken breast: 220 °C (not fan), 18 min, to 75 °C inside.
    # https://www.recipetineats.com/oven-baked-chicken-breast/
    # PROVISIONAL: Kitchen Table's breast is 34 mm thick, the recipe's 15 mm, so this passes
    # without simulating the recipe's chicken. Fix once cook/ takes piece size (ARCHITECTURE.md).
    scenario = {"food": "chicken", "method": "oven", "temp_c": 220, "max_min": minutes}
    run = subprocess.run(
        ["node", "src/recipe_validator/cook/kt.mjs"],
        input=json.dumps(scenario),
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(run.stdout)["safe"] is safe
