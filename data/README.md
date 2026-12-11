# Data

| Path | What | Licence |
|---|---|---|
| `recipes/wikibooks/recipes.jsonl` | 1,587 Wikibooks Cookbook recipes that apply heat and state times and temperatures | CC BY-SA 4.0, see its `ATTRIBUTION.md` |
| `recipes/validation_set.json` | 25 hand-picked recipes from the above, each tagged with the simulator mechanism it exercises and, where we suspect one, a known or suspected flaw | same as source |

The validation set is a smoke test: each simulator mechanism should get at least one
recipe the model handles sensibly. `suspected_issue` entries are hypotheses to confirm
with the simulator, not ground truth. The one exception is Cantonese Roast Duck's
450 °F = 200 °C, which is plainly a conversion error.

## Record format (`recipes.jsonl`)

One JSON object per line: `id`, `title`, `url`, `category`, `servings`, `stated_time`,
`ingredients` (list of strings), `steps` (ordered list), `notes`, `methods` (e.g. `bake`,
`sear`), `temperatures` (temperature/heat phrases found in the steps), `license`.

## Sources not yet included

- **USDA FSIS cooking-time and safe-temperature charts** (public domain): the best
  reference data for checking core-temperature predictions. The FSIS site refuses
  automated downloads, so these need saving by hand from fsis.usda.gov.
- **USDA MyPlate Kitchen** (mostly public domain; check each recipe's source line,
  because some come from partners with their own copyright): didn't respond to
  automated requests.
- **Project Gutenberg cookbooks** (public domain, e.g. Fannie Farmer, 1896): useful for
  variety, but times and temperatures are vague ("moderate oven").

Don't add recipes scraped from commercial sites. The list of ingredients isn't
copyrightable in the US, but the method text usually is.
