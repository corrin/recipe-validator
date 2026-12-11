# Wikibooks Cookbook recipes

`recipes.jsonl` is derived from the [Wikibooks Cookbook](https://en.wikibooks.org/wiki/Cookbook:Table_of_Contents),
via the Hugging Face dataset [gossminn/wikibooks-cookbook](https://huggingface.co/datasets/gossminn/wikibooks-cookbook)
(scraped 2024-07-31, revision `49fb73ea07d2a1380c15197db5589934937457ed`).

- **Licence:** [Creative Commons Attribution-ShareAlike 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
- **Authors:** the Wikibooks contributors. Each record's `url` links to the original page;
  that page's history lists the authors.
- **Changes:** filtered to recipes whose method applies heat and states a time and a
  temperature or heat level; restructured into ingredients / steps / notes; method and
  temperature tags added. The recipe text itself is unchanged.

Under ShareAlike, this file and anything adapted from it must stay under CC BY-SA 4.0.
That covers redistributed or edited recipe text. It doesn't cover the project's code, or
measurements and findings the simulator produces about a recipe.

Rebuild with `uv run python scripts/fetch_wikibooks.py`.
