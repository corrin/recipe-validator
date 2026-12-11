"""Fetch curated recipes into the private data repo and refresh the public citation index.

Input:  <data-repo>/sources.tsv, tab-separated: category, url, why-chosen
Output: <data-repo>/recipes/<category>/<slug>.json (full recipe, private)
        <data-repo>/raw/<slug>.html.gz             (page as fetched, private)
        data/curated_index.json in this repo        (citations only: safe to publish)

The recipe text is copyrighted, so it only ever goes into the private repo. This
public repo holds what we cite and what we conclude.

Use this for recipes you pick by hand; scripts/harvest.py finds and picks them
automatically. Fetching obeys robots.txt, waits between requests to the same host,
identifies itself honestly, and skips pages it already has.

Run from the repo root:
    uv run python scripts/collect_recipes.py --data-repo ../recipe-validator-data
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
import re
import sys
import urllib.error
import urllib.request
import urllib.robotparser
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from recipe_validator.sources.extract import extract  # noqa: E402
from recipe_validator.sources.fetch import PoliteFetcher  # noqa: E402

REPO = Path(__file__).resolve().parent.parent


def slug_for(url: str) -> str:
    p = urlparse(url)
    host = p.netloc.removeprefix("www.").split(".")[0]
    path = re.sub(r"[^a-z0-9]+", "-", p.path.lower()).strip("-")[-80:]
    return f"{host}__{path}"


def read_sources(path: Path, known: set[str]) -> list[tuple[str, str, str]]:
    rows = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            sys.exit(f"{path}:{n}: expected 'category<TAB>url[<TAB>why]'")
        category, url = parts[0].strip(), parts[1].strip()
        if category not in known:
            sys.exit(f"{path}:{n}: unknown category {category!r}")
        rows.append((category, url, parts[2].strip() if len(parts) > 2 else ""))
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--data-repo", type=Path, required=True)
    ap.add_argument("--refetch", action="store_true", help="fetch pages already saved")
    args = ap.parse_args()

    categories = json.loads((REPO / "data" / "categories.json").read_text())
    known = {c["id"] for c in categories["categories"]}
    sources = read_sources(args.data_repo / "sources.tsv", known)

    fetcher = PoliteFetcher()
    failures = []
    for category, url, why in sources:
        slug = slug_for(url)
        out = args.data_repo / "recipes" / category / f"{slug}.json"
        raw = args.data_repo / "raw" / f"{slug}.html.gz"
        if out.exists() and not args.refetch:
            continue
        try:
            html = fetcher.get(url)
        except PermissionError as e:
            failures.append((url, str(e)))
            continue
        except (urllib.error.URLError, OSError) as e:
            failures.append((url, f"fetch failed: {e}"))
            continue
        recipe = extract(html, url)
        if not recipe:
            failures.append((url, "no recipe found on page"))
            continue
        raw.parent.mkdir(parents=True, exist_ok=True)
        raw.write_bytes(gzip.compress(html.encode("utf-8")))
        out.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "id": slug,
            "category": category,
            "url": url,
            "why_chosen": why,
            "fetched": dt.date.today().isoformat(),
            **recipe,
        }
        out.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"ok   {category:22} {recipe['title']}")

    write_index(args.data_repo, categories)
    for url, reason in failures:
        print(f"FAIL {url}: {reason}", file=sys.stderr)


def write_index(data_repo: Path, categories: dict) -> None:
    """Citations only: title, publisher, authors, url. No recipe text."""
    entries = []
    for path in sorted((data_repo / "recipes").glob("*/*.json")):
        r = json.loads(path.read_text(encoding="utf-8"))
        entries.append(
            {
                "id": r["id"],
                "category": r["category"],
                "title": r["title"],
                "publisher": r.get("publisher"),
                "authors": r.get("authors", []),
                "date_published": r.get("date_published"),
                "url": r["url"],
            }
        )
    counts = {c["id"]: 0 for c in categories["categories"]}
    for e in entries:
        counts[e["category"]] += 1
    index = {"counts": counts, "recipes": entries}
    (REPO / "data" / "curated_index.json").write_text(
        json.dumps(index, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    short = {k: v for k, v in counts.items() if v < categories["minimum_per_category"]}
    if short:
        print(f"below minimum ({categories['minimum_per_category']}): {short}")


if __name__ == "__main__":
    main()
