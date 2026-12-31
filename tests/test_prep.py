import numpy as np
import pytest

from recipe_validator.kitchen import prep
from recipe_validator.kitchen.schedule import schedule


def test_neither_optimistic_nor_pessimistic_on_recipes_it_has_not_seen():
    d = prep.left_out()
    lvl = d.index.get_level_values(0)
    # each recipe scaled by a factor fitted without it
    sc = np.array([np.median((d.truth / d.guess)[lvl != r]) for r in lvl])
    err = d.guess * sc - d.truth
    assert abs(err.median()) < 30  # seconds
    assert abs((err < 0).sum() - (err > 0).sum()) <= 8
    assert (err.abs() / d.truth).median() < 0.4  # typically within about a third


def test_still_close_when_a_writer_puts_the_whole_method_in_one_paragraph():
    d = prep.left_out(merge=100)
    err = d.guess * prep.scale() - d.truth
    assert abs(err.median()) < 0.15 * d.truth.median()
    assert (err.abs() / d.truth).median() < 0.4


def test_a_step_per_method_paragraph_headings_dropped_and_waits_kept(monkeypatch):
    def fake_qwen(*_):
        return {
            "paragraphs": [
                {"text": "", "wait_min": 0, "wait_max_min": None, "needs": []},
                {
                    "text": "Peel and press 3 garlic cloves and fry them in oil",
                    "wait_min": 2,
                    "wait_max_min": None,
                    "needs": [],
                },
                {
                    "text": "Add the tomatoes and simmer",
                    "wait_min": 10,
                    "wait_max_min": 15,
                    "needs": [1],
                },
            ]
        }

    monkeypatch.setattr(prep, "ask_json", fake_qwen)
    recipe = {"title": "t", "lines": [], "paragraphs": ["Sauce", "Fry garlic", "Simmer"]}
    log = schedule(prep.timed(recipe))
    assert [s["text"][:4] for s in log] == ["Peel", "Add "]
    assert log[1]["start"] >= log[0]["end"] and log[1]["end"] - log[1]["hands_free"] == 10


def test_twelve_eggs_take_twelve_eggs_handling_and_one_fetch():
    peel = "Peel the hard-boiled eggs, cut them in half and scoop out the yolks."
    one, two, twelve = prep.seconds([peel] * 3, [{"eggs": 1}, {"eggs": 2}, {"eggs": 12}])
    assert twelve - one == pytest.approx(11 * (two - one))  # each more egg costs the same
    assert 0 < one - (two - one) < one  # the fetching, once, is part of the first egg's time
    assert 30 < two - one < 150  # seconds to peel, halve and scoop one more egg


def test_bringing_water_to_the_boil_is_timed_on_the_hob(monkeypatch):
    para = {
        "text": "Cover the eggs with water and boil 10 minutes",
        "wait_min": 10,
        "wait_max_min": None,
        "needs": [],
        "boil_ml": 2000,
        "boil_from_c": 15,
    }
    monkeypatch.setattr(prep, "ask_json", lambda *_: {"paragraphs": [para]})
    step = prep.timed({"title": "t", "lines": [], "paragraphs": ["Boil"]})["steps"][0]
    assert 14 < step["wait_min"] < 19  # 10 boiling, plus 2 litres heating on 2.2 kW: ~6
