from recipe_validator.kitchen.epic import duration, examples
from recipe_validator.kitchen.schedule import schedule, with_prep

FETCH = [
    {"verb": "open", "noun": "cupboard", "times": 1},
    {"verb": "take", "noun": "garlic", "times": 1},
    {"verb": "close", "noun": "cupboard", "times": 1},
]


def garlic(cloves: int) -> list[dict]:
    return FETCH + [
        {"verb": "peel", "noun": "garlic", "times": cloves},
        {"verb": "press", "noun": "garlic", "times": cloves},
    ]


def test_work_on_a_food_is_timed_per_item_not_per_narrated_fragment():
    # narrators split dicing an onion into several "cut onion"s; one onion is the sum of them
    onion, of = examples("cut", "onion")
    assert of == "onion"
    assert 15 < sorted(onion)[len(onion) // 2] < 60


def test_more_cloves_is_more_work_but_one_trip_to_the_cupboard():
    one, three = duration(garlic(1))[1], duration(garlic(3))[1]
    fetch = duration(FETCH)[1]
    assert three - fetch > 2.5 * (one - fetch)


def test_a_food_with_few_examples_borrows_its_category():
    assert examples("cut", "parsley")[1] == "spices and herbs and sauces"


def test_a_step_waits_for_its_ingredients_to_be_ready():
    jobs = [
        {"ingredients": ["garlic"], "seconds": [60, 90, 120]},
        {"ingredients": [], "seconds": [10, 15, 20]},
    ]
    recipe = {"steps": [{"text": "fry garlic", "hands_min": 1, "wait_min": 0, "uses": ["garlic"]}]}
    log = {s["text"]: s for s in schedule(with_prep(recipe, jobs))}
    assert log["fry garlic"]["start"] >= log["get garlic ready"]["end"] == 1.5
