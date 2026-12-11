"""Extract schema.org Recipe data embedded in recipe web pages.

Most publishers embed a JSON-LD `Recipe` object for search engines. It carries the
ingredient list, ordered steps and ISO 8601 durations in a predictable shape, so we
use it in place of scraping page layout.
"""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from typing import Any

_DURATION_RE = re.compile(
    r"^P(?:(?P<d>\d+(?:\.\d+)?)D)?"
    r"(?:T(?:(?P<h>\d+(?:\.\d+)?)H)?(?:(?P<m>\d+(?:\.\d+)?)M)?(?:(?P<s>\d+(?:\.\d+)?)S)?)?$"
)


class _JsonLdCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.blocks: list[str] = []
        self._in = False
        self._buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "script" and (dict(attrs).get("type") or "").lower() == "application/ld+json":
            self._in = True
            self._buf = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._in:
            self.blocks.append("".join(self._buf))
            self._in = False

    def handle_data(self, data: str) -> None:
        if self._in:
            self._buf.append(data)


def iso_duration_minutes(value: str | None) -> float | None:
    """'PT1H30M' -> 90.0. Returns None for missing or unparseable values."""
    if not value or not isinstance(value, str):
        return None
    m = _DURATION_RE.match(value.strip())
    if not m or not any(m.groupdict().values()):
        return None
    parts = {k: float(v) if v else 0.0 for k, v in m.groupdict().items()}
    return parts["d"] * 1440 + parts["h"] * 60 + parts["m"] + parts["s"] / 60


def _walk(node: Any):
    if isinstance(node, list):
        for item in node:
            yield from _walk(item)
    elif isinstance(node, dict):
        yield node
        for key in ("@graph", "mainEntity", "itemListElement"):
            if key in node:
                yield from _walk(node[key])


def _is_recipe(node: dict) -> bool:
    t = node.get("@type")
    return t == "Recipe" or (isinstance(t, list) and "Recipe" in t)


def _text(value: Any) -> str:
    if isinstance(value, str):
        return " ".join(value.split())
    if isinstance(value, dict):
        return _text(value.get("text") or value.get("name") or "")
    return ""


def _steps(instructions: Any) -> list[dict]:
    """Flatten recipeInstructions into [{'section': str | None, 'text': str}]."""
    out: list[dict] = []

    def visit(node: Any, section: str | None) -> None:
        if isinstance(node, str):
            for line in re.split(r"\n+", node):
                if line.strip():
                    out.append({"section": section, "text": _text(line)})
        elif isinstance(node, list):
            for item in node:
                visit(item, section)
        elif isinstance(node, dict):
            if node.get("@type") == "HowToSection":
                visit(node.get("itemListElement", []), _text(node.get("name")) or section)
            else:
                text = _text(node)
                if text:
                    out.append({"section": section, "text": text})

    visit(instructions, None)
    return out


def _names(value: Any) -> list[str]:
    if value is None:
        return []
    items = value if isinstance(value, list) else [value]
    return [n for n in (_text(i) for i in items) if n]


def extract_recipe(html: str) -> dict | None:
    """Return the first schema.org Recipe in the page, normalised, or None."""
    collector = _JsonLdCollector()
    collector.feed(html)
    for block in collector.blocks:
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue
        for node in _walk(data):
            if not _is_recipe(node):
                continue
            yield_ = node.get("recipeYield")
            if isinstance(yield_, list):
                yield_ = next((str(y) for y in yield_ if y), None)
            return {
                "title": _text(node.get("name")),
                "authors": _names(node.get("author")),
                "publisher": (_names(node.get("publisher")) or [None])[0],
                "date_published": node.get("datePublished"),
                "yield": str(yield_) if yield_ is not None else None,
                "prep_minutes": iso_duration_minutes(node.get("prepTime")),
                "cook_minutes": iso_duration_minutes(node.get("cookTime")),
                "total_minutes": iso_duration_minutes(node.get("totalTime")),
                "ingredients": [_text(i) for i in node.get("recipeIngredient") or [] if _text(i)],
                "steps": _steps(node.get("recipeInstructions")),
                "jsonld": node,
            }
    return None
