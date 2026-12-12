from recipe_validator.kitchen.epic import task


def test_dicing_an_onion_takes_a_couple_of_minutes():
    # one home cook timed a 230 g onion at 1 min 40 s (nwedible.com); EPIC's cooks should agree
    t = task("onion", {"peel", "cut"})
    assert t.n > 20
    assert 60 < t.median < 180
