import numpy as np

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


def test_prep_in_the_ingredient_list_becomes_a_step_before_the_step_that_uses_it(monkeypatch):
    def fake_qwen(*_):
        return {
            "steps": [
                {
                    "step": 0,
                    "uses": [
                        {
                            "food": "garlic",
                            "quote": "3 garlic cloves, pressed",
                            "work": ["peel", "press"],
                        },
                        {"food": "oil", "quote": "2 tbsp olive oil", "work": ["measure"]},
                        {"food": "salmon", "quote": "4 salmon fillets, skin removed", "work": []},
                    ],
                }
            ]
        }

    monkeypatch.setattr(prep, "ask_json", fake_qwen)
    recipe = {
        "title": "t",
        "lines": [],
        "steps": [{"text": "Combine garlic and oil", "hands_min": 1, "wait_min": 0, "needs": []}],
    }
    r = prep.timed(recipe)
    assert [s["text"] for s in r["steps"]] == [
        "Peel and press 3 garlic cloves, pressed",
        "Combine garlic and oil",
    ]
    log = {s["text"]: s for s in schedule(r)}
    assert (
        log["Combine garlic and oil"]["start"]
        >= log["Peel and press 3 garlic cloves, pressed"]["end"]
        > 0
    )
