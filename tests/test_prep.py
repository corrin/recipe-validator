import json
from unittest.mock import patch

import numpy as np

from recipe_validator.kitchen import prep
from recipe_validator.kitchen.schedule import schedule


def test_capture_unions_overlaps_only_within_each_clip():
    fixture = {
        "recipe": {
            "steps": {"step": "Mix", "untimed": "Rest"},
            "captures": [
                {
                    "prep_times": {"step": [{"video": "A", "start": 0, "end": 5}]},
                    "step_times": {
                        "step": [
                            {"video": "A", "start": 3, "end": 7},
                            {"video": "B", "start": 2, "end": 6},
                        ]
                    },
                }
            ],
        }
    }
    with patch.object(prep, "_recipes_json", return_value=json.dumps(fixture)):
        assert prep.captures.__wrapped__().seconds.tolist() == [11.0, 0.0]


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
