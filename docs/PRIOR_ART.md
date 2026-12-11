# Prior art: recipe collection

Surveyed before writing any collection code, to reuse what exists and build only the
gaps.

## Parsers (page → structured recipe)

| Tool | Language | Notes | Verdict |
|---|---|---|---|
| [recipe-scrapers](https://github.com/hhursev/recipe-scrapers) | Python, MIT | ~750 site-specific parsers + schema.org fallback. Doesn't fetch; doesn't bypass bot protection. Maintained, frequent releases | **Used** (`sources/extract.py`) |
| [recipe-scrapers (npm)](https://cdn.jsdelivr.net/npm/recipe-scrapers@1.10.0/README.md) | TypeScript | Port of the above, Zod-validated | Not needed |
| [scrape-schema-recipe](https://pypi.org/project/scrape-schema-recipe/) | Python, Apache-2.0 | Generic schema.org Recipe → dict, built on extruct | Subsumed by recipe-scrapers |
| [extruct](https://awesome.ecosyste.ms/projects/github.com%2Fscrapinghub%2Fextruct) | Python | JSON-LD/Microdata/RDFa/OpenGraph extraction; the layer under the above | Indirect |
| [krip](https://pkg.go.dev/github.com/borschtapp/krip) | Go | Microdata + OpenGraph + JSON-LD, CLI | Wrong language |
| [recipe-scraper](https://lib.rs/crates/recipe-scraper) | Rust | Single early release | Too immature |
| [recipe_scraper](https://pub.dev/packages/recipe_scraper) | Dart | JSON-LD only | Wrong language |
| [scrape-recipe-schema](https://github.com/arcetros/scrape-recipe-schema) | JS | Small schema.org reader | Subsumed |
| [openeats-recipe-scraper](https://pypi.org/project/openeats-recipe-scraper) | Python | Older fork of the same idea | Superseded |

## Applications that import recipes

| Tool | How it imports | Lesson |
|---|---|---|
| [Mealie](https://www.github.com/mealie-recipes/mealie/issues/3524) | recipe-scrapers; bookmarklet sends URL | Site parsers break when sites redesign; keep the library current |
| Tandoor | recipe-scrapers; can accept saved page source | Saving the HTML lets you re-parse without refetching. We keep raw pages for this |

## Ingredient-line parsers (for the next stage)

| Tool | Notes |
|---|---|
| [NYTimes ingredient-phrase-tagger](https://github.com/NYTimes/ingredient-phrase-tagger) | CRF model NYT Cooking used on its own recipes; unmaintained |
| [mtlynch fork](https://github.com/mtlynch/ingredient-phrase-tagger) | Maintained fork |
| [strangetom/ingredient-parser](https://github.com/strangetom/ingredient-parser) | Modern Python library, trained on NYT-format data among others. **Candidate** for parsing quantities and sizes |

## Existing datasets

| Dataset | Size | Source of recipes | Fit for calibration |
|---|---|---|---|
| RecipeNLG | 2.2M | scraped from many sites, mostly user-submitted | No: unreviewed |
| Recipe1M+ | 1M | mostly user recipe sites | No |
| Food.com / Allrecipes dumps | 0.2–1M+ | user-submitted | No |
| [3A2M+](https://service.tib.eu/ldmservice/dataset/08672a98-0885-4a42-9320-61b9c4f15fd4) | 2M | extends RecipeNLG with time and temperature entity labels | Useful later for parser training, not as ground truth |
| [Epicurious (Kaggle)](https://github.com/NewsAppsUMD/recipe-dataset) | ~13–20k | Bon Appétit / Gourmet test-kitchen recipes | **Promising**: tested publisher, but Kaggle-only and unofficially scraped |
| Wikibooks Cookbook | 3.9k | community | Parser and flaw-finder tests only |

## What nobody provides, so we built it

- **Finding recipes by category.** Parsers take a URL; datasets are untargeted. We read
  publishers' sitemaps and match slugs to our 15 categories (`scripts/harvest.py`).
- **Judging a recipe's usefulness for calibration.** `sources/screen.py` scores whether
  heat steps are timed, internal temperatures stated, and sizes given, and rejects
  appliances the simulator doesn't model.
