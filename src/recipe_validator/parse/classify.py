"""Give each trusted recipe its dish type, using Qwen, and report coverage.

recipe-scrapers reads the page; Qwen (Alibaba Model Studio's OpenAI-compatible API)
picks the dish type from the title and ingredients. Results go to
<data_dir>/dish_types.jsonl; recipes already there are skipped, so a rerun only fills
gaps. Every dish type needs at least MINIMUM recipes so the checkers see every style of
cooking; the report flags any that fall short.

    uv run python -m recipe_validator.parse.classify ../recipe-validator-data
"""

import gzip
import json
import os
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from openai import OpenAI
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
)
PROMPT = (
    "Classify this recipe by the main way it is cooked and what it is. "
    f"Choose exactly one dish type from: {', '.join(DISH_TYPES)}. "
    'Reply as JSON: {"dish_type": "..."}'
)


def classify(row: dict, data_dir: Path) -> dict:
    html = gzip.decompress((data_dir / row["file"]).read_bytes()).decode()
    recipe = scrape_html(html, org_url=row["url"], supported_only=False)
    reply = client.chat.completions.create(
        model=MODEL,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": PROMPT},
            {"role": "user", "content": f"{recipe.title()}\n" + "\n".join(recipe.ingredients())},
        ],
    )
    dish_type = json.loads(reply.choices[0].message.content).get("dish_type")
    return {"url": row["url"], "dish_type": dish_type if dish_type in DISH_TYPES else "other"}


def main(data_dir: Path) -> None:
    out = data_dir / "dish_types.jsonl"
    done = {json.loads(line)["url"] for line in out.open()} if out.exists() else set()
    rows = [json.loads(line) for line in (data_dir / "index.jsonl").open()]
    todo = [r for r in rows if r["url"] not in done]
    with out.open("a") as f, ThreadPoolExecutor(8) as pool:
        for result in pool.map(lambda r: classify(r, data_dir), todo):
            f.write(json.dumps(result) + "\n")
    print(f"classified {len(todo)} recipes with {MODEL}")
    counts = Counter(json.loads(line)["dish_type"] for line in out.open())
    for dish_type in DISH_TYPES:
        short = "  <- below minimum" if counts[dish_type] < MINIMUM else ""
        print(f"{dish_type:20} {counts[dish_type]:5}{short}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
