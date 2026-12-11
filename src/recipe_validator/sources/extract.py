"""Turn a fetched recipe page into our record format, using recipe-scrapers.

recipe-scrapers (MIT, https://github.com/hhursev/recipe-scrapers) is the parser that
Mealie and Tandoor use for importing recipes. It has site-specific parsers for ~750
sites and falls back to schema.org markup for others. It does no fetching itself.
"""

from __future__ import annotations

from recipe_scrapers import scrape_html


def extract(html: str, url: str) -> dict | None:
    """Return the recipe in `html` (fetched from `url`), or None if there isn't one."""
    try:
        s = scrape_html(html, org_url=url, supported_only=False)
        data = s.to_json()
    except Exception:  # noqa: BLE001 - the library raises many types for "no recipe here"
        return None
    steps = data.get("instructions_list") or [
        line for line in (data.get("instructions") or "").split("\n") if line.strip()
    ]
    if not data.get("title") or not steps:
        return None
    return {
        "title": data["title"],
        "authors": [data["author"]] if data.get("author") else [],
        "publisher": data.get("site_name") or data.get("host"),
        "yield": data.get("yields"),
        "prep_minutes": data.get("prep_time"),
        "cook_minutes": data.get("cook_time"),
        "total_minutes": data.get("total_time"),
        "ingredients": data.get("ingredients") or [],
        "ingredient_groups": data.get("ingredient_groups"),
        "steps": [{"section": None, "text": " ".join(t.split())} for t in steps],
        "notes": data.get("notes"),
    }
