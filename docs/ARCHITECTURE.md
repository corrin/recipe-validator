# Architecture

## Goal

Given one recipe, report the places where following it literally gives a bad result:
an ingredient undercooked, burnt, pale or tough; steps in the wrong order or that can't
be done in the time allowed; quantities out of proportion.

Every step uses the best existing tool or dataset; we write as little as we can.

## Three checkers

| Checker | Package | Question | Fails on |
|---|---|---|---|
| Food simulator | `cook/` | Is every ingredient cooked the right amount? | raw, pale, tough, dry, burnt |
| Cook simulator | `kitchen/` | Are the steps in the right order, with sensible timing? | impossible timing, wrong order, unclear steps |
| Taste checker | `taste/` | Are the quantities and ratios right? | too much salt, not enough liquid for the rice, a cake that won't rise |

`cook/` matters most. Each checker builds training data from known-good recipes and
compares a new recipe against it. A trusted recipe the checkers flag anyway is worth a
look: either the publisher got it wrong, or the model is missing something.

```
get/      trusted recipes ──► recipe-validator-data (private)
parse/    recipe ──► ingredients (quantity, size, start temperature) and steps
          (action, heat, duration or "until golden"), with any guesses recorded
kitchen/  robot cook follows the steps as written, on one clock; putting the tray in the
          oven gives that item oven heat, "until golden" looks at the item in cook/
cook/     each piece of food under the heat it is given
taste/    quantities and ratios per dish type
report:   findings with step references, evidence, and the recipe's publisher and link
```

## Phases

1. **Collect trusted recipes. Done (Dec 2026).** 1,604 recipes from seven test-kitchen
   publishers, in the private data repo: the training data. A recipe is in only if its
   publisher tests its recipes and nothing shows this one was an exception. The owner's
   Paprika library is kept separately and is not training data. The spider is rerun only
   to refresh the corpus.
2. **Build the simulations**, starting with `cook/`.

## Tools and data, per stage

**`get/`**: Scrapy over the publishers' sitemaps; Paprika exported with one `sqlite3` query.

**`parse/`**: Qwen sorts each recipe into a dish type (`parse/classify.py`), so
coverage of every style of cooking can be checked. Claude Opus writes each recipe in the English Recipe Flow Graph schema
(Yamakata et al.) plus timings. ingredient-parser parses ingredient lines and matches each
to a USDA FoodData Central record. quantulum3 and Pint cross-check the numbers. Test sets:
CaT-Bench (step order), ARA (action graphs), the r-FG corpus.

**`cook/`**: [Kitchen Table](https://github.com/Bytesizedinfo/kitchen-table), a 3D food
simulator with sourced parameters (git submodule in `vendor/`, run headless under Node by
`cook/kt.mjs`). Ground truth: USDA FSIS time-at-temperature tables for safety, Douglas
Baldwin's sous-vide heating tables for validation. Our fork adds ovens (preheated or
cold, fan, any steam level, with condensation onto cold food; profiles for a Bosch HBA63S451A
and an Anova Precision Oven 2.0), a Miele KM 7678 FL induction hob, and foods at the recipe's
weight and thickness; `kt.mjs` only drives it.

**`kitchen/`**: SimPy keeps the clock, with the cook's hands, burners and oven as
resources. Each step's time, prep included, comes from the most similar of HD-EPIC's timed
recipe steps, scaled so that on HD-EPIC's own recipes, each predicted from the others, it is
neither optimistic nor pessimistic; prep a recipe puts in its ingredient list becomes steps
of its own first. CaptainCook4D's recorded recipes with labelled mistakes, and Recipe2Plan's scenarios, are
test cases. Kitchen Table's `World` already has burners, a pan that cools under cold food,
and a pot, so the robot may drive it directly.

**`taste/`**: FoodData Central (composition, cup-to-gram portions) through
ingredient-parser; FAO/INFOODS densities as fallback; a short list of standard ratios
(bread, pastry, custard, rice); ranges per dish type learned from the corpora.

**Validation data**: Food.com Recipes and Reviews (522k recipes, 1.4M reviews). Claude
mines the reviews for failure evidence ("needed 10 more minutes").

## Future: correction

Rerun the checkers on small edits to a recipe (add the garlic later, start the potatoes
10 minutes earlier, cut thinner) and suggest the edits that clear findings.
