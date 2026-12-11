import json

from recipe_validator.sources.jsonld import extract_recipe, iso_duration_minutes


def page(payload: object) -> str:
    return (
        "<html><head>"
        '<script type="application/ld+json">{"@type": "WebSite", "name": "x"}</script>'
        f'<script type="application/ld+json">{json.dumps(payload)}</script>'
        "</head><body>...</body></html>"
    )


def test_iso_durations():
    assert iso_duration_minutes("PT1H30M") == 90
    assert iso_duration_minutes("PT45M") == 45
    assert iso_duration_minutes("P1DT2H") == 1560
    assert iso_duration_minutes("PT90S") == 1.5
    assert iso_duration_minutes("") is None
    assert iso_duration_minutes("PT") is None
    assert iso_duration_minutes("about an hour") is None


def test_recipe_inside_graph_with_sections():
    payload = {
        "@context": "https://schema.org",
        "@graph": [
            {"@type": "Organization", "name": "Test Kitchen"},
            {
                "@type": ["Recipe"],
                "name": "Roast  Thing",
                "author": [{"@type": "Person", "name": "A Cook"}],
                "publisher": {"@type": "Organization", "name": "Test Kitchen"},
                "recipeYield": ["4", "4 servings"],
                "cookTime": "PT25M",
                "recipeIngredient": ["1 thing", " 2 tsp salt "],
                "recipeInstructions": [
                    {
                        "@type": "HowToSection",
                        "name": "Prep",
                        "itemListElement": [{"@type": "HowToStep", "text": "Heat oven to 425°F."}],
                    },
                    {"@type": "HowToStep", "text": "Roast 25 minutes."},
                ],
            },
        ],
    }
    r = extract_recipe(page(payload))
    assert r["title"] == "Roast Thing"
    assert r["authors"] == ["A Cook"]
    assert r["publisher"] == "Test Kitchen"
    assert r["yield"] == "4"
    assert r["cook_minutes"] == 25
    assert r["ingredients"] == ["1 thing", "2 tsp salt"]
    assert r["steps"] == [
        {"section": "Prep", "text": "Heat oven to 425°F."},
        {"section": None, "text": "Roast 25 minutes."},
    ]


def test_plain_string_instructions_split_on_newlines():
    r = extract_recipe(page({"@type": "Recipe", "name": "X", "recipeInstructions": "A.\n\nB."}))
    assert [s["text"] for s in r["steps"]] == ["A.", "B."]


def test_no_recipe():
    assert extract_recipe(page({"@type": "Article", "name": "Not a recipe"})) is None
    assert extract_recipe("<script type='application/ld+json'>{broken</script>") is None
