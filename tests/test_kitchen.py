from recipe_validator.kitchen.schedule import schedule


def step(text, hands, wait=0, needs=()):
    return {"text": text, "hands_min": hands, "wait_min": wait, "needs": list(needs)}


def test_cook_preheats_the_oven_before_chopping():
    # Written chop-first, a sensible cook still turns the oven on first and chops while it heats.
    recipe = {
        "steps": [step("chop", 6), step("preheat", 0.5, wait=10), step("roast", 1, 15, [0, 1])]
    }
    log = {s["text"]: s for s in schedule(recipe)}
    assert log["preheat"]["start"] == 0
    assert log["roast"]["start"] == 10.5
    assert log["roast"]["end"] == 26.5
