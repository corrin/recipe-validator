# Data

The simulator is only as good as what it's calibrated against, so data comes in tiers,
each trusted for different things.

| Tier | Trusted for | Where |
|---|---|---|
| 1. Measured references | the physics: core temperature vs time, safe endpoints | to come: USDA FSIS charts, published heating tables |
| 2. Tested, published recipes | calibration: what real tested methods achieve with real equipment | private repo `corrin/recipe-validator-data`; citations in `curated_index.json` |
| 3. Community recipes (Wikibooks) | parser robustness; finding errors in unreviewed recipes | `recipes/wikibooks/` |

**Tier 3 is never used to set simulator parameters.** It's unreviewed, and it contains
real errors, which makes it a good test of the flaw finder and a bad source of truth.

## Tier 2: curated, tested recipes

`categories.json` defines 15 categories, one per mechanism the simulator has to get
right (poultry pieces, whole birds, steaks, braises, wrapped/layered, frying, breads,
sugar work…), with a minimum of 12 recipes each and the inclusion rules.

Recipe text is copyrighted, so it stays in the private data repo.
`scripts/harvest.py` finds and selects recipes (see `docs/PRIOR_ART.md` for what it
reuses); `curated_index.json` lists only what we cite:
title, publisher, authors, URL. Findings from the simulator are published here; the
recipes themselves are not.

## Tier 3: Wikibooks (CC BY-SA 4.0)

| Path | What |
|---|---|
| `recipes/wikibooks/recipes.jsonl` | 1,587 Wikibooks Cookbook recipes that apply heat and state times and temperatures. See `ATTRIBUTION.md` |
| `recipes/validation_set.json` | 25 of them, picked to cover each mechanism, with suspected flaws noted |

`suspected_issue` entries are hypotheses for the simulator to confirm. The exception is
Cantonese Roast Duck's 450 °F = 200 °C, which is plainly a conversion error.

Record format: one JSON object per line: `id`, `title`, `url`, `category`, `servings`,
`stated_time`, `ingredients`, `steps`, `notes`, `methods`, `temperatures`, `license`.

## Sources not yet reachable

The USDA (FSIS, MyPlate) and US military recipe sites (Armed Forces Recipe Service:
1,600+ tested, public-domain recipes) refuse connections from cloud machines. They need
downloading by hand.
