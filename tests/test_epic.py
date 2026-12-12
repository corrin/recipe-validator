from recipe_validator.kitchen.epic import noun, prep, verb
from recipe_validator.kitchen.schedule import schedule, with_prep


def garlic(cloves: int) -> dict:
    return {
        "name": "garlic",
        "item": "garlic",
        "kept": "cupboard",
        "prep": ["peel", "press"],
        "units": cloves,
        "waste": True,
        "put_back": True,
    }


def seconds(steps: list[dict], what: str) -> float:
    return sum(s["timing"].median for s in steps if s["step"].split()[0] == what)


def test_recipe_words_are_epic_classes():
    assert (noun("red onion"), noun("cherry tomatoes"), verb("dice"), verb("juice")) == (
        "onion",
        "tomato",
        "cut",
        "squeeze",
    )


def test_pressed_garlic_starts_with_finding_it_and_ends_with_it_put_away():
    steps = [s["step"] for s in prep([garlic(3)])]
    assert steps[0] == "fetch from the cupboard"
    assert {"bin the waste", "rest back in the cupboard", "presser into the sink"} <= set(steps)
    # the work alone was 47 s in EPIC; the whole job is more
    assert 60 < sum(s["timing"].median for s in prep([garlic(3)])) < 300


def test_more_cloves_is_more_pressing_but_one_trip_to_the_cupboard():
    one, three = prep([garlic(1)]), prep([garlic(3)])
    assert seconds(three, "press") > 2.5 * seconds(one, "press")
    assert seconds(three, "fetch") == seconds(one, "fetch")


def test_lemon_zest_and_juice_come_from_one_lemon():
    lemon = {"item": "lemon", "kept": "fridge", "units": 1, "put_back": False}
    steps = prep(
        [
            lemon | {"name": "zest", "prep": ["grate"], "waste": False},
            lemon | {"name": "juice", "prep": ["cut", "squeeze"], "waste": True},
        ]
    )
    assert sum("fetch" in s["step"] for s in steps) == 1


def test_a_step_waits_for_its_ingredients_to_be_ready():
    recipe = {
        "ingredients": [garlic(3)],
        "steps": [{"text": "fry garlic", "hands_min": 1, "wait_min": 0, "uses": ["garlic"]}],
    }
    log = {s["text"]: s for s in schedule(with_prep(recipe, prep(recipe["ingredients"])))}
    assert log["fry garlic"]["start"] >= log["get the garlic ready"]["end"] > 1
