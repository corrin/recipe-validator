from recipe_validator.sources.screen import assess, categories_for_url


def recipe(title: str, steps: list[str], ingredients: int = 5) -> dict:
    return {
        "title": title,
        "ingredients": ["1.5 lb chicken thighs"] + [f"item {i}" for i in range(ingredients - 1)],
        "steps": [{"section": None, "text": s} for s in steps],
        "cook_minutes": 25,
    }


def test_url_slugs_sort_into_categories():
    assert categories_for_url("https://x.com/crispy-chicken-thighs-recipe") == ["poultry-pieces"]
    assert "frying" in categories_for_url("https://x.com/recipes/southern-fried-chicken")
    assert "poultry-pieces" not in categories_for_url("https://x.com/chicken-thigh-salad")
    assert categories_for_url("https://x.com/bacon-wrapped-pork-tenderloin/") == ["layered-wrapped"]
    assert categories_for_url("https://x.com/about-us") == []


def test_checkable_recipe_scores_well():
    r = recipe(
        "Crispy Chicken Thighs",
        [
            "Heat oven to 425°F.",
            "Roast thighs skin side up for 25 to 30 minutes, until an instant-read thermometer registers 175°F.",
            "Rest 5 minutes.",
        ],
    )
    a = assess(r, ["poultry-pieces"])
    assert a.category == "poultry-pieces"
    assert a.score >= 8
    assert "states internal temperature" in a.reasons


def test_rejects_unmodelled_appliances_and_vague_methods():
    slow = recipe("Chicken Thighs", ["Cook in a slow cooker on low for 6 hours."])
    assert assess(slow, ["poultry-pieces"]).category is None
    vague = recipe("Chicken Thighs", ["Season well.", "Roast until done."])
    assert assess(vague, ["poultry-pieces"]).category is None


def test_title_must_confirm_category():
    r = recipe("Chicken Stock", ["Simmer 3 hours over low heat."])
    assert assess(r, ["poultry-pieces"]).category is None
