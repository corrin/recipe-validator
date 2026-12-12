from recipe_validator.kitchen.epic import task


def test_washing_tomatoes_includes_fetching_them_and_putting_them_down():
    # rinsing alone is about 23 s in EPIC; the whole task (find, carry to the sink, wash, put the
    # washed tomatoes down) is minutes
    t = task("tomato", {"wash"}, ("tap", "sink", "colander"))
    assert t.n >= 10
    assert 120 < t.median < 400


def test_dicing_an_onion_from_the_pantry_takes_a_few_minutes():
    t = task("onion", {"peel", "cut"}, ("knife", "board:chopping", "bin"))
    assert t.n >= 5
    assert 120 < t.median < 400
