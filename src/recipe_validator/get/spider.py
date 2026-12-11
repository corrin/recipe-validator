"""Collect trusted recipes from publishers that test their recipes.

Scrapy does the work: sitemaps, robots.txt, throttling, retries, caching. This file
only says where to look (PUBLISHERS), what to keep (complete schema.org recipes), and
where to save it. Dish types are assigned later, in parse/. Each page is kept with
scripts and styles stripped and schema.org JSON-LD kept, plus an index line.

    uv run scrapy runspider src/recipe_validator/get/spider.py -a data_dir=../recipe-validator-data
"""

import gzip
import re
import shutil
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
        "MAX_PER_SITE": 400,  # pages queued per publisher, before non-recipe pages are dropped
        "LOG_LEVEL": "INFO",
        "FEEDS": {"%(data_dir)s/index.jsonl": {"format": "jsonlines", "mode": "overwrite"}},
    }

    def __init__(self, data_dir: str = "recipe-data", **kwargs):
        super().__init__(**kwargs)
        self.data_dir = Path(data_dir).resolve()
        shutil.rmtree(self.data_dir / "pages", ignore_errors=True)
        self.queued = dict.fromkeys(PUBLISHERS, 0)

    def sitemap_filter(self, entries):
        cap = self.settings.getint("MAX_PER_SITE")
        for entry in entries:
            url = urlparse(entry["loc"])
            if url.path.endswith((".xml", ".xml.gz")):
                yield entry  # child sitemaps
            elif self.queued.get(url.netloc, cap) < cap:
                self.queued[url.netloc] += 1
                yield entry

    def parse(self, response):
        ld = response.css('script[type="application/ld+json"]').getall()
        if not any("recipeIngredient" in b and "recipeInstructions" in b for b in ld):
            return  # not a complete recipe
        if re.search(r'"author"[^\]]{0,200}Ina Garten', " ".join(ld)):
            return  # syndicated from her cookbooks, not tested by the publisher
        host = urlparse(response.url).netloc.removeprefix("www.")
        slug = urlparse(response.url).path.strip("/").removesuffix(".html").replace("/", "_")[-100:]
        path = Path("pages") / host / f"{slug}.html.gz"
        page = remove_tags_with_content(response.text, ("script", "style", "svg", "noscript"))
        (self.data_dir / path).parent.mkdir(parents=True, exist_ok=True)
        (self.data_dir / path).write_bytes(gzip.compress(("\n".join(ld) + page).encode()))
        yield {
            "publisher": host,
            "title": response.css("meta[property='og:title']::attr(content)").get()
            or response.css("title::text").get(),
            "url": response.url,
            "file": str(path),
        }
