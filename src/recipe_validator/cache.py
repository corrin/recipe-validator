"""One on-disk cache for every paid or slow call (Qwen, USDA, Kitchen Table runs), so the
same question is never asked twice. It lives in the private data repo, next to the pages."""

from pathlib import Path

from diskcache import Cache

cache = Cache(Path(__file__).parents[3] / "recipe-validator-data" / "cache")
