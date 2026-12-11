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

The simulator is calibrated on a corpus of training recipes. The aim is to stay at the
lowest fidelity that still catches real failures, not to build a physics engine. See
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

A later version will suggest fixes too: reordering steps, adjusting times and heat.

## Stages

Each stage is a separate module under `src/recipe_validator/`, run on its own:

| Stage | Module | Built on | Status |
|---|---|---|---|
| 1. Get trusted recipes | `get/` | [Scrapy](https://scrapy.org) | spider ready; categories in `get/categories.toml` |
| 2. Parse recipes | `parse/` | [recipe-scrapers](https://github.com/hhursev/recipe-scrapers), [ingredient-parser](https://github.com/strangetom/ingredient-parser) | not started |
| 3. Simulate the food cooking | `cook/` | numpy | 1D heat model (`cook/thermal.py`) |
| 4. Simulate the cook and timing | `kitchen/` | not chosen yet | not started |

We write as little code as possible: if a maintained library does the job, we use it.

### Stage 1: getting recipes

Recipes come only from publishers that document a testing process (test kitchens or
tester panels), sorted into dish types (casseroles, soups, curries, cakes, biscuits…),
at least 12 of each. Recipe text is copyrighted, so pages are saved to a separate
private data repo; this repo publishes only code and findings.

```bash
uv run scrapy runspider src/recipe_validator/get/spider.py -a data_dir=../recipe-validator-data -o ../recipe-validator-data/index.jsonl
```

## Example

```python
from recipe_validator.cook.thermal import BACON, CHICKEN_THIGH, Layer, oven, simulate

bare = simulate([Layer(CHICKEN_THIGH, 25)], oven(200))
wrapped = simulate([Layer(BACON, 4), Layer(CHICKEN_THIGH, 25), Layer(BACON, 4)], oven(200))
print(f"bare: {bare.minutes:.0f} min, bacon-wrapped: {wrapped.minutes:.0f} min to 74 °C")
```

## Development

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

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
| USDA FoodData Central | water/fat/protein per ingredient → thermal properties | `FDC_API_KEY` |

In Claude Code cloud sessions:

- **USDA FoodData Central:** the key is a network secret, and the proxy adds the
  `X-Api-Key` header to requests to `api.nal.usda.gov`. Code should still send the header
  (any placeholder value, e.g. `FDC_API_KEY=proxy-injected`), because the proxy overwrites it.
- **Anthropic:** network secrets can't be used for `api.anthropic.com`, so
  `ANTHROPIC_API_KEY` has to be set as an environment variable in the environment's
  settings.
