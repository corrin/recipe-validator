"""Collect trusted recipes, by dish type, from publishers that test their recipes.

Scrapy does the work: sitemaps, robots.txt, throttling, retries, caching. This file
only says where to look (PUBLISHERS), what to keep (categories.toml), and where to
save it. Parsing is a later stage; here we keep each page (scripts and styles
stripped, schema.org JSON-LD kept) plus an index line.

    uv run scrapy runspider src/recipe_validator/get/spider.py -a data_dir=../recipe-validator-data
"""

import gzip
import re
import shutil
import tomllib
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

from scrapy.spiders import SitemapSpider
from w3lib.html import remove_tags_with_content

# Publishers that document a recipe-testing process.
PUBLISHERS = [
    "www.kingarthurbaking.com",
    "leitesculinaria.com",
    "www.tasteofhome.com",
    "www.bbcgoodfood.com",
    "www.womensweeklyfood.com.au",
    "www.goodhousekeeping.com",
    "www.recipetineats.com",
]
CONFIG = tomllib.loads((Path(__file__).parent / "categories.toml").read_text())
CATEGORIES = {
    # matches must start at a word boundary: "rice" shouldn't hit "thrice"
    name: (
        re.compile(rf"(?<![a-z])(?:{c['match']})"),
        re.compile(c["exclude"]) if c.get("exclude") else None,
    )
    for name, c in CONFIG["categories"].items()
}


def category_of(url: str) -> str | None:
    slug = urlparse(url).path.rstrip("/").rsplit("/", 1)[-1].lower()
    for name, (match, exclude) in CATEGORIES.items():
        if match.search(slug) and not (exclude and exclude.search(slug)):
            return name
    return None


class TrustedRecipes(SitemapSpider):
    name = "trusted_recipes"
    sitemap_urls = [f"https://{host}/robots.txt" for host in PUBLISHERS]
    sitemap_follow = [r"^(?!.*(author|tag|categor|video|image|news|product|shop|page-sitemap))"]
    custom_settings = {
        "USER_AGENT": "recipe-validator/0.1 (research; +https://github.com/corrin/recipe-validator)",
        "ROBOTSTXT_OBEY": True,
        "AUTOTHROTTLE_ENABLED": True,
        "DOWNLOAD_DELAY": 3,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 1,
        "HTTPCACHE_ENABLED": True,
        "MAX_PER_SITE": 12,  # per category, counted before non-recipe pages are dropped
        "LOG_LEVEL": "INFO",
        "FEEDS": {"%(data_dir)s/index.jsonl": {"format": "jsonlines", "mode": "overwrite"}},
    }

    def __init__(self, data_dir: str = "recipe-data", **kwargs):
        super().__init__(**kwargs)
        self.data_dir = Path(data_dir).resolve()
        shutil.rmtree(self.data_dir / "pages", ignore_errors=True)
        self.queued = Counter()

    def sitemap_filter(self, entries):
        cap = self.settings.getint("MAX_PER_SITE")
        for entry in entries:
            category = category_of(entry["loc"])
            key = (urlparse(entry["loc"]).netloc, category)
            if category and self.queued[key] < cap:
                self.queued[key] += 1
                yield entry
            elif urlparse(entry["loc"]).path.endswith((".xml", ".xml.gz")):
                yield entry  # child sitemaps

    def parse(self, response):
        ld = response.css('script[type="application/ld+json"]').getall()
        if not any("recipeIngredient" in b and "recipeInstructions" in b for b in ld):
            return  # not a complete recipe
        if re.search(r'"author"[^\]]{0,200}Ina Garten', " ".join(ld)):
            return  # syndicated from her cookbooks, not tested by the publisher
        host = urlparse(response.url).netloc.removeprefix("www.")
        slug = urlparse(response.url).path.strip("/").removesuffix(".html").replace("/", "_")[-100:]
        category = category_of(response.url)
        path = Path("pages") / category / f"{host}__{slug}.html.gz"
        page = remove_tags_with_content(response.text, ("script", "style", "svg", "noscript"))
        (self.data_dir / path).parent.mkdir(parents=True, exist_ok=True)
        (self.data_dir / path).write_bytes(gzip.compress(("\n".join(ld) + page).encode()))
        yield {
            "category": category,
            "publisher": host,
            "title": response.css("meta[property='og:title']::attr(content)").get()
            or response.css("title::text").get(),
            "url": response.url,
            "file": str(path),
        }
