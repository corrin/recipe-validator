"""Find, screen and select tested recipes from publisher sites, into the private data repo.

For each publisher: read its sitemaps, pick URLs whose slug suggests one of our
categories, fetch a sample of them politely, parse it with recipe-scrapers, and score
how checkable it is (timed heat steps, stated internal temperatures, sizes given).
The best recipes per category, spread across publishers, are saved to the data repo.
A full report of every candidate, including rejects and why, goes to
<data-repo>/harvest_report.json for review.

Run it on any machine that can reach the publishers (Python 3.12+, uv, git):

    uv run python scripts/harvest.py --data-repo ../recipe-validator-data --push

Takes roughly 30-60 minutes: fetches are spaced 4 s apart per site, and the sites are
fetched in parallel. Fetched pages are cached in <data-repo>/.cache, so a rerun after
an interruption is quick.
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import gzip
import hashlib
import json
import random
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlparse

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))
from recipe_validator.sources.extract import extract  # noqa: E402
from recipe_validator.sources.fetch import PoliteFetcher  # noqa: E402
from recipe_validator.sources.screen import assess, categories_for_url  # noqa: E402

PUBLISHERS = {
    # host: why it qualifies
    "www.seriouseats.com": "recipes developed and tested by staff and contributing test cooks",
    "www.kingarthurbaking.com": "test kitchen; baking specialist",
    "www.saveur.com": "states every recipe is tested multiple times",
    "leitesculinaria.com": "volunteer tester network; two-week testing; ~68% pass",
    "www.tasteofhome.com": "'Test Kitchen Approved' process",
    "www.bbcgoodfood.com": "advertises triple-tested recipes",
    "www.womensweeklyfood.com.au": "Australian Women's Weekly Test Kitchen",
    "www.goodhousekeeping.com": "Good Housekeeping Institute test kitchen",
    "www.177milkstreet.com": "Milk Street test kitchen",
}
SKIP_SITEMAP = re.compile(
    r"author|tag|categor|video|image|gallery|news|article|page-sitemap|product|shop|collection|post_tag|attachment",
    re.I,
)
NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
MIN_SCORE = 4.0


def log(msg: str) -> None:
    print(msg, flush=True)


def cache_path(data_repo: Path, url: str) -> Path:
    return data_repo / ".cache" / (hashlib.sha1(url.encode()).hexdigest() + ".html.gz")


def cached_get(fetcher: PoliteFetcher, data_repo: Path, url: str) -> str:
    path = cache_path(data_repo, url)
    if path.exists():
        return gzip.decompress(path.read_bytes()).decode("utf-8")
    html = fetcher.get(url)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(html.encode("utf-8")))
    return html


def sitemap_urls(fetcher: PoliteFetcher, data_repo: Path, host: str, limit: int = 60) -> list[str]:
    """All page URLs from the host's sitemaps, following sitemap indexes."""
    queue = list(fetcher.sitemaps(host))
    seen: set[str] = set()
    pages: list[str] = []
    while queue and len(seen) < limit:
        sm = queue.pop(0)
        if sm in seen:
            continue
        seen.add(sm)
        try:
            root = ET.fromstring(cached_get(fetcher, data_repo, sm).lstrip().encode("utf-8"))
        except Exception as e:  # noqa: BLE001 - any parse/fetch failure just skips this sitemap
            log(f"  {host}: skipped sitemap {sm} ({type(e).__name__}: {e})")
            continue
        if root.tag == f"{NS}sitemapindex":
            children = [loc.text.strip() for loc in root.iter(f"{NS}loc") if loc.text]
            recipe_like = [c for c in children if "recipe" in c.lower()]
            queue += [c for c in (recipe_like or children) if not SKIP_SITEMAP.search(c)]
        else:
            pages += [loc.text.strip() for loc in root.iter(f"{NS}loc") if loc.text]
    return pages


def harvest_host(host: str, data_repo: Path, per_cat_candidates: int, seed: int) -> list[dict]:
    fetcher = PoliteFetcher()
    if fetcher.robots(host) is None:
        log(f"{host}: unreachable (robots.txt could not be read); skipping")
        return [{"host": host, "error": "unreachable"}]
    urls = sitemap_urls(fetcher, data_repo, host)
    log(f"{host}: {len(urls)} URLs in sitemaps")
    buckets: dict[str, list[str]] = defaultdict(list)
    for url in urls:
        for cat in categories_for_url(url):
            buckets[cat].append(url)
    rng = random.Random(seed)
    results = []
    for cat, cat_urls in sorted(buckets.items()):
        rng.shuffle(cat_urls)
        for url in cat_urls[:per_cat_candidates]:
            row = {"host": host, "url": url, "hinted": categories_for_url(url)}
            try:
                html = cached_get(fetcher, data_repo, url)
            except PermissionError:
                row["rejected"] = "robots.txt disallows"
                results.append(row)
                continue
            except Exception as e:  # noqa: BLE001
                row["rejected"] = f"fetch failed: {e}"
                results.append(row)
                continue
            recipe = extract(html, url)
            if not recipe:
                row["rejected"] = "no recipe found on page"
                results.append(row)
                continue
            a = assess(recipe, row["hinted"])
            row.update(title=recipe["title"], category=a.category, score=a.score, reasons=a.reasons)
            if a.category is None:
                row["rejected"] = "; ".join(a.reasons)
            else:
                row["recipe"] = recipe
            results.append(row)
        log(f"{host}: {cat} done ({len(results)} candidates so far)")
    return results


def select(rows: list[dict], per_category: int) -> dict[str, list[dict]]:
    """Best per category, round-robin across publishers so no single site dominates."""
    by_cat: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    seen_titles: set[str] = set()
    for r in sorted(rows, key=lambda r: -r.get("score", 0)):
        if "recipe" not in r or r["score"] < MIN_SCORE:
            continue
        key = re.sub(r"\W+", " ", r["title"].lower()).strip()
        if key in seen_titles:
            continue
        seen_titles.add(key)
        by_cat[r["category"]][r["host"]].append(r)
    chosen: dict[str, list[dict]] = {}
    for cat, hosts in by_cat.items():
        picks: list[dict] = []
        while len(picks) < per_category and any(hosts.values()):
            for host in sorted(hosts, key=lambda h: -(hosts[h][0]["score"] if hosts[h] else -1)):
                if hosts[host] and len(picks) < per_category:
                    picks.append(hosts[host].pop(0))
        chosen[cat] = picks
    return chosen


def save(data_repo: Path, chosen: dict[str, list[dict]], rows: list[dict]) -> None:
    today = dt.date.today().isoformat()
    sources = []
    for cat, picks in sorted(chosen.items()):
        for r in picks:
            p = urlparse(r["url"])
            slug = (
                p.netloc.removeprefix("www.").split(".")[0]
                + "__"
                + re.sub(r"[^a-z0-9]+", "-", p.path.lower()).strip("-")[-80:]
            )
            out = data_repo / "recipes" / cat / f"{slug}.json"
            out.parent.mkdir(parents=True, exist_ok=True)
            why = f"auto score {r['score']}: " + ", ".join(r["reasons"])
            record = {
                "id": slug,
                "category": cat,
                "url": r["url"],
                "why_chosen": why,
                "publisher_testing": PUBLISHERS.get(p.netloc),
                "fetched": today,
                **r["recipe"],
            }
            out.write_text(
                json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
            raw = data_repo / "raw" / f"{slug}.html.gz"
            raw.parent.mkdir(parents=True, exist_ok=True)
            raw.write_bytes(cache_path(data_repo, r["url"]).read_bytes())
            sources.append(f"{cat}\t{r['url']}\t{why}")
    (data_repo / "sources.tsv").write_text(
        "# category\turl\twhy chosen\n" + "\n".join(sources) + "\n", encoding="utf-8"
    )
    report = [{k: v for k, v in r.items() if k != "recipe"} for r in rows]
    (data_repo / "harvest_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    gitignore = data_repo / ".gitignore"
    if ".cache/" not in (gitignore.read_text() if gitignore.exists() else ""):
        with open(gitignore, "a") as f:
            f.write(".cache/\n")


def push(data_repo: Path) -> None:
    def git(*args: str) -> None:
        subprocess.run(["git", "-C", str(data_repo), *args], check=True)

    git("add", "-A")
    if subprocess.run(["git", "-C", str(data_repo), "diff", "--cached", "--quiet"]).returncode == 0:
        log("nothing new to commit")
        return
    git("commit", "-m", f"Harvest tested recipes ({dt.date.today().isoformat()})")
    git("push")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--data-repo", type=Path, required=True)
    ap.add_argument("--per-category", type=int, default=18, help="recipes to keep per category")
    ap.add_argument(
        "--candidates", type=int, default=25, help="pages to fetch per category per site"
    )
    ap.add_argument("--hosts", nargs="*", default=list(PUBLISHERS))
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--push", action="store_true", help="commit and push the data repo when done")
    args = ap.parse_args()
    data_repo = args.data_repo.resolve()
    if not (data_repo / ".git").exists():
        sys.exit(f"{data_repo} is not a git checkout of recipe-validator-data")

    rows: list[dict] = []
    with cf.ThreadPoolExecutor(max_workers=len(args.hosts)) as pool:
        futures = [
            pool.submit(harvest_host, h, data_repo, args.candidates, args.seed) for h in args.hosts
        ]
        for fut in cf.as_completed(futures):
            rows += fut.result()

    chosen = select(rows, args.per_category)
    save(data_repo, chosen, rows)

    cats = json.loads((REPO / "data" / "categories.json").read_text())
    log("\nselected per category:")
    for c in cats["categories"]:
        n = len(chosen.get(c["id"], []))
        flag = "" if n >= cats["minimum_per_category"] else "   <-- below minimum"
        log(f"  {c['id']:22} {n:3}{flag}")
    per_host = defaultdict(int)
    for picks in chosen.values():
        for r in picks:
            per_host[r["host"]] += 1
    log("by publisher: " + ", ".join(f"{h} {n}" for h, n in sorted(per_host.items())))
    for r in rows:
        if r.get("error"):
            log(f"  {r['host']}: {r['error']}")
    if args.push:
        push(data_repo)


if __name__ == "__main__":
    main()
