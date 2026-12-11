"""End-to-end harvest against a fake site: sitemap index -> pages -> selection -> files."""

import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

from recipe_validator.sources.fetch import PoliteFetcher

HOST = "www.example-testkitchen.com"
BASE = f"https://{HOST}"


def recipe_page(title: str, steps: list[str]) -> str:
    data = {
        "@context": "https://schema.org",
        "@type": "Recipe",
        "name": title,
        "author": {"@type": "Person", "name": "Test Cook"},
        "recipeIngredient": ["6 bone-in chicken thighs (about 2 lb)", "1 tsp salt", "1 tbsp oil"],
        "recipeInstructions": [{"@type": "HowToStep", "text": s} for s in steps],
        "cookTime": "PT35M",
        "recipeYield": "4",
    }
    return (
        f'<html><head><script type="application/ld+json">{json.dumps(data)}</script></head></html>'
    )


GOOD_STEPS = [
    "Heat oven to 425°F.",
    "Roast thighs 30 to 35 minutes, until an instant-read thermometer registers 175°F.",
]
SITE = {
    f"{BASE}/robots.txt": f"User-agent: *\nDisallow: /private/\nSitemap: {BASE}/sitemap_index.xml\n",
    f"{BASE}/sitemap_index.xml": f"""<?xml version="1.0"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <sitemap><loc>{BASE}/recipe-sitemap.xml</loc></sitemap>
  <sitemap><loc>{BASE}/author-sitemap.xml</loc></sitemap>
</sitemapindex>""",
    f"{BASE}/recipe-sitemap.xml": f"""<?xml version="1.0"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>{BASE}/roasted-chicken-thighs</loc></url>
  <url><loc>{BASE}/chicken-thighs-in-the-slow-cooker</loc></url>
  <url><loc>{BASE}/vague-chicken-thighs</loc></url>
  <url><loc>{BASE}/private/secret-chicken-thighs</loc></url>
  <url><loc>{BASE}/about-us</loc></url>
</urlset>""",
    f"{BASE}/roasted-chicken-thighs": recipe_page("Roasted Chicken Thighs", GOOD_STEPS),
    f"{BASE}/chicken-thighs-in-the-slow-cooker": recipe_page(
        "Chicken Thighs in the Slow Cooker", ["Cook in a slow cooker on low for 6 hours."]
    ),
    f"{BASE}/vague-chicken-thighs": recipe_page(
        "Vague Chicken Thighs", ["Season well.", "Roast until done."]
    ),
}


@pytest.fixture
def harvest(monkeypatch):
    def fake_get(self, url, host):
        if url not in SITE:
            raise OSError(f"404 {url}")
        return SITE[url]

    monkeypatch.setattr(PoliteFetcher, "_get", fake_get)
    path = Path(__file__).resolve().parent.parent / "scripts" / "harvest.py"
    spec = importlib.util.spec_from_file_location("harvest", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_harvest_end_to_end(harvest, tmp_path):
    data_repo = tmp_path / "data"
    data_repo.mkdir()
    subprocess.run(["git", "init", "-q", str(data_repo)], check=True)

    rows = harvest.harvest_host(HOST, data_repo, per_cat_candidates=10, seed=1)
    by_url = {r["url"].rsplit("/", 1)[-1]: r for r in rows}

    assert "about-us" not in by_url  # not a category candidate
    assert by_url["secret-chicken-thighs"]["rejected"] == "robots.txt disallows"
    assert "appliance" in by_url["chicken-thighs-in-the-slow-cooker"]["rejected"]
    assert "no stated time" in by_url["vague-chicken-thighs"]["rejected"]
    good = by_url["roasted-chicken-thighs"]
    assert good["category"] == "poultry-pieces" and good["score"] >= 8

    chosen = harvest.select(rows, per_category=5)
    assert [r["title"] for r in chosen["poultry-pieces"]] == ["Roasted Chicken Thighs"]

    harvest.save(data_repo, chosen, rows)
    saved = json.loads(
        (
            data_repo
            / "recipes"
            / "poultry-pieces"
            / "example-testkitchen__roasted-chicken-thighs.json"
        ).read_text()
    )
    assert saved["steps"][1]["text"].startswith("Roast thighs 30 to 35 minutes")
    assert "roasted-chicken-thighs" in (data_repo / "sources.tsv").read_text()
    report = json.loads((data_repo / "harvest_report.json").read_text())
    assert all("recipe" not in r for r in report)
    assert (data_repo / ".gitignore").read_text() == ".cache/\n"
