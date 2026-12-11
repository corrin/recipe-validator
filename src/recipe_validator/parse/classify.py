"""Give each trusted recipe its dish type, using Qwen, and report coverage.

recipe-scrapers reads the page; Qwen (Alibaba Model Studio's OpenAI-compatible API)
picks the dish type from the title and the publisher's own tags. This is only a rough
check that the corpus covers many styles of cooking, so it uses a cheap model. Answers
are kept in <data_dir>/parse.sqlite, so no recipe is sent twice. The report flags any
dish type with fewer than MINIMUM recipes.

    uv run python -m recipe_validator.parse.classify ../recipe-validator-data
"""

import gzip
import json
import os
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from openai import OpenAI, OpenAIError
from recipe_scrapers import scrape_html

DISH_TYPES = [
    *("casseroles", "soups", "stews-braises", "curries", "roasts", "grills-barbecue"),
    *("stir-fries", "pan-fried", "deep-fried", "savoury-pies", "pasta", "rice-grains"),
    *("eggs", "fish-seafood", "vegetables", "breads", "cakes", "biscuits-cookies"),
    *("slices-bars", "pastry-tarts", "desserts-puddings", "sauces-preserves", "other"),
]
MINIMUM = 12
MODEL = os.environ.get("QWEN_MODEL", "qwen3.8-flash")
client = OpenAI(
    base_url=os.environ.get(
        "QWEN_BASE_URL", "https://token-plan.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1"
    ),
    api_key=os.environ.get("DASHSCOPE_API_KEY", "proxy-injected"),  # cloud proxy adds the key
    timeout=60,
)
PROMPT = (
    "Classify this recipe by the main way it is cooked and what it is. "
    f"Choose exactly one dish type from: {', '.join(DISH_TYPES)}. "
    'Reply as JSON: {"dish_type": "..."}'
)


def tags(recipe) -> str:
    """The publisher's own category and keyword tags, which usually settle the dish type."""
    found = []
    for field in (recipe.category, recipe.keywords, recipe.ingredients):
        try:
            found.append(str(field()))
        except Exception:  # recipe-scrapers raises when a page lacks the field
            pass
    return "\n".join(found)


def classify(row: dict, data_dir: Path) -> dict | None:
    """Returns None if the call fails; the recipe is retried on the next run."""
    html = gzip.decompress((data_dir / row["file"]).read_bytes()).decode()
    recipe = scrape_html(html, org_url=row["url"], supported_only=False)
    try:
        reply = client.chat.completions.create(
            model=MODEL,
            extra_body={"enable_thinking": False},  # a tag lookup needs no reasoning
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": PROMPT},
                {"role": "user", "content": f"{recipe.title()}\n{tags(recipe)}"},
            ],
        )
    except OpenAIError as error:
        print(f"skipped {row['url']}: {error}")
        return None
    dish_type = json.loads(reply.choices[0].message.content).get("dish_type")
    return {"url": row["url"], "dish_type": dish_type if dish_type in DISH_TYPES else "other"}


def main(data_dir: Path) -> None:
    # One Qwen call per recipe, ever: answers are stored as they arrive and never re-asked.
    db = sqlite3.connect(data_dir / "parse.sqlite")
    db.execute("CREATE TABLE IF NOT EXISTS dish_types (url TEXT PRIMARY KEY, dish_type, model)")
    done = {url for (url,) in db.execute("SELECT url FROM dish_types")}
    rows = [json.loads(line) for line in (data_dir / "index.jsonl").open()]
    todo = [r for r in rows if r["url"] not in done]
    with ThreadPoolExecutor(8) as pool:
        for result in pool.map(lambda r: classify(r, data_dir), todo):
            if result is None:
                continue
            db.execute("INSERT INTO dish_types VALUES (?, ?, ?)", (*result.values(), MODEL))
            db.commit()
    print(f"classified {len(todo)} recipes with {MODEL}")
    counts = dict(db.execute("SELECT dish_type, count(*) FROM dish_types GROUP BY dish_type"))
    for dish_type in DISH_TYPES:
        short = "  <- below minimum" if counts.get(dish_type, 0) < MINIMUM else ""
        print(f"{dish_type:20} {counts.get(dish_type, 0):5}{short}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
