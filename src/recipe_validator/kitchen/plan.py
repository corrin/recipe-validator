"""What the cook does to get each ingredient ready, as EPIC-KITCHENS-100 actions, from Qwen.

The robot starts standing in the middle of the kitchen with nothing out. Qwen writes out every
action, in EPIC's own verb and noun classes so that each one has measured examples (epic.py):
going to where it's kept, getting it and the tools out, the prep the recipe asks for, putting it
ready in a bowl, binning the waste, putting the rest back; and finally the tools in the sink.
"""

import json
from typing import Literal

from pydantic import BaseModel, Field, create_model

from recipe_validator.kitchen.epic import duration, examples, nouns, verbs
from recipe_validator.parse.qwen import ask_json
from recipe_validator.parse.recipe import MODEL

PROMPT = """You plan a home cook's every movement, in the action classes of EPIC-KITCHENS-100.
The cook starts standing in the middle of the kitchen with nothing out. For each ingredient,
or several that come from the same thing (lemon zest and lemon juice share one lemon), list
in order every action to get it ready: open where it's kept (fridge, freezer, cupboard,
drawer), take it, close; take out each tool the first time it's needed; the prep the recipe
asks for and nothing more; put it ready in a bowl or on a plate; throw peel, skin, ends or
stalks in the bin; put back what's left of the pack. Give each action's times: for work on a
food, how many whole ones (3 for three garlic cloves each peeled, 1 onion, 4 fillets; for
small things done together, handfuls); otherwise how often it's done. Finish with one job,
for no ingredients, that puts the tools in the sink."""


def _schema(ingredients: list[str]) -> str:
    action = create_model(
        "Action",
        verb=(Literal[tuple(verbs().key)], ...),
        noun=(Literal[tuple(nouns().key)], ...),
        times=(int, Field(ge=1)),
    )
    job = create_model(
        "Job",
        ingredients=(list[Literal[tuple(ingredients)]], ...),
        actions=(list[action], ...),
    )

    class Plan(BaseModel):
        jobs: list[job]

    return json.dumps(Plan.model_json_schema())


def plan(recipe: dict) -> list[dict]:
    """Each job: the ingredients it gets ready, its actions ({verb, noun, times, of: whose
    EPIC examples timed it}) and its quartiles in seconds."""
    names = [i["name"] for i in recipe["ingredients"]]
    text = "\n".join(["Ingredient lines:", *recipe["lines"], "", "Ingredient names:", *names])
    jobs = ask_json(MODEL, PROMPT, text, _schema(names))["jobs"]
    for j in jobs:
        for a in j["actions"]:
            a["of"] = examples(a["verb"], a["noun"])[1]
        j["seconds"] = duration(j["actions"]).round().tolist()
    return jobs
