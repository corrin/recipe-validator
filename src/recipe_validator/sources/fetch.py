"""Polite HTTP fetching: robots.txt, per-host delay, honest user agent."""

from __future__ import annotations

import threading
import time
import urllib.error
import urllib.request
import urllib.robotparser
from urllib.parse import urlparse

USER_AGENT = "recipe-validator/0.1 (research; +https://github.com/corrin/recipe-validator)"


class PoliteFetcher:
    def __init__(self, delay_s: float = 4.0, timeout_s: float = 60.0) -> None:
        self.delay_s = delay_s
        self.timeout_s = timeout_s
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
        self._last_hit: dict[str, float] = {}
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    def _lock(self, host: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(host, threading.Lock())

    def robots(self, host: str) -> urllib.robotparser.RobotFileParser | None:
        with self._lock(host):
            if host not in self._robots:
                rp = urllib.robotparser.RobotFileParser()
                try:
                    rp.parse(self._get(f"https://{host}/robots.txt", host).splitlines())
                except (urllib.error.URLError, OSError):
                    rp = None  # unreachable robots.txt: treat the host as off limits
                self._robots[host] = rp
            return self._robots[host]

    def allowed(self, url: str) -> bool:
        rp = self.robots(urlparse(url).netloc)
        return bool(rp and rp.can_fetch(USER_AGENT, url))

    def sitemaps(self, host: str) -> list[str]:
        rp = self.robots(host)
        found = (rp.site_maps() if rp else None) or []
        return found or [f"https://{host}/sitemap.xml"]

    def get(self, url: str) -> str:
        """Fetch a page the site's robots.txt allows. Raises PermissionError otherwise."""
        if not self.allowed(url):
            raise PermissionError(f"robots.txt disallows {url}")
        host = urlparse(url).netloc
        with self._lock(host):
            return self._get(url, host)

    def _get(self, url: str, host: str) -> str:
        wait = self.delay_s - (time.monotonic() - self._last_hit.get(host, 0.0))
        if wait > 0:
            time.sleep(wait)
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                body = resp.read()
                if resp.headers.get("Content-Encoding") == "gzip" or url.endswith(".gz"):
                    import gzip

                    body = gzip.decompress(body)
                charset = resp.headers.get_content_charset() or "utf-8"
                return body.decode(charset, errors="replace")
        finally:
            self._last_hit[host] = time.monotonic()
