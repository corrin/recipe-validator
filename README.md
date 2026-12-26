# Recipe Validator

Can one cook follow a recipe as written, and what happens to the food if they do?
Recipe Validator runs the instructions against a model of the food and a timeline
for the cook. It helps identify assumptions worth checking in a real kitchen.

This is one cooking simulator project across two repositories.
[Kitchen Table](https://github.com/corrin/kitchen-table/tree/oven-and-food-sizes)
models heat, moisture, food size and appliances. This repository parses the
recipe, chooses scenarios and [drives the engine through Node](src/recipe_validator/cook/kt.mjs).
The Python report combines the simulated results with prep time and nutrition.

## Try the simulator

From a clone of this repository with Git and Node installed, initialise the pinned
engine and run these two commands in Bash or PowerShell. After the submodule
download this experiment runs offline without API keys or recipe data.

```sh
git submodule update --init
echo '{"food":"chicken","method":"oven","temp_c":220,"minutes":18,"thickness_mm":15}' | node src/recipe_validator/cook/kt.mjs
echo '{"food":"chicken","method":"oven","temp_c":220,"minutes":18,"thickness_mm":35}' | node src/recipe_validator/cook/kt.mjs
```

Compare `coreT` (centre temperature in °C) and `timeline` in the JSON results.
At engine revision `38bc03c`, the two runs give about 77°C and 46°C respectively.
A recipe that specifies only the oven setting and duration can leave a crucial
detail unstated. These are model outputs, never food safety guidance.

## What works today

- [Recipe parsing](src/recipe_validator/parse/) uses [recipe-scrapers](https://github.com/hhursev/recipe-scrapers) and Qwen to structure ingredients and steps. Review guessed values before blaming the recipe.
- [Cooking](src/recipe_validator/cook/simulate.py) estimates the best time window for each modelled ingredient under different oven conditions.
- [Prep](src/recipe_validator/kitchen/prep.py) estimates hands-on time from similar [HD-EPIC](https://hd-epic.github.io) steps. The [SimPy schedule](src/recipe_validator/kitchen/schedule.py) models what one cook can fit around unattended cooking.
- [Nutrition](src/recipe_validator/taste/nutrition.py) estimates nutrients and energy density using USDA FoodData Central.

Comparing ingredient ratios with trusted recipes and suggesting automatic fixes
remain goals. See the [architecture notes](docs/ARCHITECTURE.md) for the design.

## Run a complete recipe

Install Python 3.12+, [uv](https://docs.astral.sh/uv/) and Node. Initialise the
submodule as above. The full report also needs the private recipe collection in
`../recipe-validator-data`. Choose a `file` value from its `index.jsonl` and
substitute it for the example path below. Keep the pages and caches private.

Set `DASHSCOPE_API_KEY` for Qwen and `FDC_API_KEY` for USDA in your environment.
Uncached calls use external services and may incur charges. The first prep run
may also download annotations and an embedding model.

```sh
uv sync
uv run python -m recipe_validator.check pages/fish-seafood/example.html.gz
```

Compare the [report](src/recipe_validator/check.py) with the original instructions.
If an ingredient is ready too early, check its assumed size and the oven setup
before changing the recipe. If two steps need attention at once, inspect the
one-cook schedule.

## Development

```sh
uv run pytest
uv run ruff check .
```

Make physics changes in [the Kitchen Table fork](https://github.com/corrin/kitchen-table#readme).
Test them against the same recipe before updating the submodule pin here.
The [collection spider](src/recipe_validator/get/spider.py) writes a fresh index.
Use a separate output directory to avoid overwriting an existing collection.

```sh
uv run scrapy runspider src/recipe_validator/get/spider.py -a data_dir=../recipe-validator-sample
```

In cloud sessions with a configured network proxy, the proxy can supply the
FoodData Central and Qwen credentials. The Qwen token plan uses
`token-plan.ap-southeast-1.maas.aliyuncs.com`. Keep local keys out of Git.

## Acknowledgements

This project stands on the work of recipe writers and test kitchens who develop recipes,
test them and publish them for free. We validate their recipes; we don't republish them.
Every finding about a recipe names its publisher and links to the original.

- [RecipeTin Eats](https://www.recipetineats.com) (Nagi Maehashi)
- [The Australian Women's Weekly](https://www.womensweeklyfood.com.au)
- [King Arthur Baking](https://www.kingarthurbaking.com)
- [Leite's Culinaria](https://leitesculinaria.com) (David Leite)
- [Taste of Home](https://www.tasteofhome.com)
- [BBC Good Food](https://www.bbcgoodfood.com)
- [Good Housekeeping](https://www.goodhousekeeping.com)

The food simulator also owes a lot to [Kitchen Table](https://github.com/Bytesizedinfo/kitchen-table),
a 3D food simulator whose sourced parameter table pointed us to much of the food science
we use. We cite those original papers directly.

How long each step takes comes from [HD-EPIC](https://hd-epic.github.io) (Perrett et al.,
University of Bristol, CVPR 2025): 9 people filmed cooking 69 recipes in their own kitchens,
with each recipe step's prep and the step itself timed. We use its annotations unchanged.
They are under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/), so the
timings can't be used commercially. Steps are matched by meaning with the
[BGE](https://huggingface.co/BAAI/bge-small-en-v1.5) sentence embedding (BAAI), run with
fastembed.

Thank you.

## Licence

GNU General Public License v3.0 or later; see [LICENSE](LICENSE). Kitchen Table is a git
submodule under its own terms, not part of this licence.
