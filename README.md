# recipe-validator

Finds recipes that won't work as written, before anyone cooks them.

What it checks:

1. **Will the food come out right?** A lightweight cooking simulator follows each ingredient
   through the recipe: core temperature, surface drying, browning, burning. It flags
   problems like "the chicken is still at 60 °C when the recipe says serve" or "the garlic
   goes in at the start of a 12-minute sear and will burn".
2. **Can a cook actually follow it?** Each step is turned into concrete actions and run
   past a simulated robot cook. That catches unclear instructions ("cook until done": done
   how?) and impossible timing ("mince two cloves of garlic while the onions soften for
   45 seconds" when mincing takes about 60).
3. **Are the quantities right?** Each ratio (salt, liquid, flour to fat to sugar) is
   compared with what trusted recipes of the same dish type use.

Each checker learns what normal looks like from known-good recipes by publishers that test
them, then compares a new recipe against that.

Every step stands on existing tools and datasets; see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

A later version will suggest fixes too: reordering steps, adjusting times and heat.

## Stages

Each stage is a separate module under `src/recipe_validator/`, run on its own:

| Stage | Module | Built on | Status |
|---|---|---|---|
| 1. Get trusted recipes | `get/` | [Scrapy](https://scrapy.org) | done: corpus in the private data repo |
| 2. Parse recipes | `parse/` | [recipe-scrapers](https://github.com/hhursev/recipe-scrapers), Qwen, [ingredient-parser](https://github.com/strangetom/ingredient-parser), [quantulum3](https://github.com/nielstron/quantulum3) | dish types (`parse/classify.py`); ingredients and steps (`parse/recipe.py`) |
| 3. Simulate the food cooking | `cook/` | [Kitchen Table](https://github.com/Bytesizedinfo/kitchen-table) (Node) | best-time window per ingredient and oven scenario (`cook/simulate.py`) |
| 4. Simulate the cook and timing | `kitchen/` | [SimPy](https://simpy.readthedocs.io), [HD-EPIC](https://hd-epic.github.io), [fastembed](https://github.com/qdrant/fastembed) | one-cook timeline (`kitchen/schedule.py`); each step's time, prep included, from the most similar steps real cooks were timed doing (`kitchen/prep.py`) |
| 5. Check quantities and ratios | `taste/` | USDA FoodData Central | nutrition and energy density per serving (`taste/nutrition.py`) |

### One recipe, end to end

```bash
uv run python -m recipe_validator.check pages/fish-seafood/<page>.html.gz
```

Prints the parsed recipe, when each ingredient is at its best in each of our ovens (Bosch
HBA63S451A: 3D hot air preheated, conventional from cold; Anova Precision Oven 2.0:
convection, dry and 100 % steam), a one-cook timeline, and nutrition per serving. Every Qwen, USDA and Kitchen
Table answer is cached in the data repo (`cache/`), so a rerun costs nothing.

### Stage 1: getting recipes

Recipes come only from publishers that document a testing process (test kitchens or
tester panels). Stage 2 sorts them into dish types (casseroles, soups, curries, cakes,
biscuits…) and reports any type with fewer than 12. Recipe text is copyrighted, so pages are saved to a separate
private data repo; this repo publishes only code and findings.
See [Acknowledgements](#acknowledgements) for the publishers.

```bash
uv run scrapy runspider src/recipe_validator/get/spider.py -a data_dir=../recipe-validator-data
```

## Example

```bash
git submodule update --init   # Kitchen Table, in vendor/
echo '{"food": "chicken", "method": "oven", "temp_c": 220}' | node src/recipe_validator/cook/kt.mjs
# {"minutes":…, "coreT":73.9, "safe":true, "doneness":"cooked, juicy", "yield":…}
```

## Development

Requires Python 3.12+, [uv](https://docs.astral.sh/uv/) and Node.

```bash
uv sync
```

```bash
uv run pytest
```

```bash
uv run ruff check .
```

### Credentials

Code that calls external services reads keys from the environment and never from the repo:

| Service | Used for | Variable |
|---|---|---|
| Anthropic API | parsing recipe steps; the simulated robot cook | `ANTHROPIC_API_KEY` |
| Qwen (Alibaba Model Studio) | sorting recipes into dish types | `DASHSCOPE_API_KEY` |
| USDA FoodData Central | water/fat/protein per ingredient → thermal properties | `FDC_API_KEY` |

In Claude Code cloud sessions:

- **USDA FoodData Central:** the key is a network secret, and the proxy adds the
  `X-Api-Key` header to requests to `api.nal.usda.gov`. Code should still send the header
  (any placeholder value, e.g. `FDC_API_KEY=proxy-injected`), because the proxy overwrites it.
- **Qwen:** the key is a network secret for `token-plan.ap-southeast-1.maas.aliyuncs.com`
  (a Model Studio Token Plan key works only on the plan's own base URL).
- **Anthropic:** network secrets can't be used for `api.anthropic.com`, so
  `ANTHROPIC_API_KEY` has to be set as an environment variable in the environment's
  settings.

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
