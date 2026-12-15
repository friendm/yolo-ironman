"""A polite HTTP session: an honest User-Agent, robots.txt (rules and Crawl-delay) obeyed, a pause between
requests, and retries that back off (and honour Retry-After) when a server is busy."""

from __future__ import annotations

import logging
import os
import time
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

log = logging.getLogger(__name__)

# Says who we are and where to read about the crawler (the site's /bot/ page), like search engines do.
BOT_NAME = "NewPullsBot"
_CONTACT = os.environ.get("SCRAPER_CONTACT_URL") or (os.environ.get("SITE_URL", "").rstrip("/") + "/bot/")
USER_AGENT = f"Mozilla/5.0 (compatible; {BOT_NAME}/1.0; +{_CONTACT})" if _CONTACT != "/bot/" else f"{BOT_NAME}/1.0"

# Never faster than this, whatever a scraper asks for.
MIN_DELAY = 1.0
# A Crawl-delay above this is capped (and logged) rather than stalling the daily run for hours.
MAX_CRAWL_DELAY = 30.0


class RobotsDisallowed(RuntimeError):
    """The site's robots.txt asks crawlers not to fetch this URL, so we don't."""


class PoliteSession(requests.Session):
    """A requests.Session that obeys robots.txt, waits between requests and retries transient errors."""

    def __init__(self, delay: float = MIN_DELAY, timeout: float = 120.0, retries: int = 4, robots: bool = True):
        super().__init__()
        self.delay = max(delay, MIN_DELAY)
        self.timeout = timeout
        self.robots = robots
        self._last = 0.0
        self._rules: dict[str, RobotFileParser | None] = {}
        self._host_delay: dict[str, float] = {}
        self.headers["User-Agent"] = USER_AGENT
        retry = Retry(
            total=retries,
            backoff_factor=2,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=None,  # ASP.NET postbacks are POSTs; retry them too.
            respect_retry_after_header=True,
        )
        adapter = HTTPAdapter(max_retries=retry)
        self.mount("https://", adapter)
        self.mount("http://", adapter)

    def _robots_for(self, url: str) -> RobotFileParser | None:
        """The host's robots.txt, read once per session. None (everything allowed) when there isn't one,
        as RFC 9309 says for a missing or unreadable file; a server error means try again next run."""
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._rules:
            rules = None
            try:
                resp = super().request("GET", origin + "/robots.txt", timeout=30, allow_redirects=True)
                kind = resp.headers.get("content-type", "")
                if resp.status_code == 200 and "html" not in kind:
                    rules = RobotFileParser()
                    rules.parse(resp.text.splitlines())
                elif resp.status_code >= 500:
                    raise RobotsDisallowed(f"{origin}/robots.txt answered {resp.status_code}; not crawling it now")
            except requests.RequestException as exc:
                log.info("%s/robots.txt unreachable (%s); treating as no robots.txt", origin, exc)
            self._rules[origin] = rules
            crawl_delay = rules.crawl_delay(BOT_NAME) if rules else None
            if crawl_delay:
                wanted = float(crawl_delay)
                if wanted > MAX_CRAWL_DELAY:
                    log.warning("%s asks for a %ss crawl delay; using %ss", origin, wanted, MAX_CRAWL_DELAY)
                self._host_delay[origin] = min(wanted, MAX_CRAWL_DELAY)
        return self._rules[origin]

    def _delay_for(self, url: str) -> float:
        parts = urlsplit(url)
        return max(self.delay, self._host_delay.get(f"{parts.scheme}://{parts.netloc}", 0.0))

    def request(self, method, url, **kwargs):  # type: ignore[override]
        if self.robots:
            rules = self._robots_for(url)
            if rules is not None and not rules.can_fetch(BOT_NAME, url):
                raise RobotsDisallowed(f"robots.txt disallows {url}")
        wait = self._last + self._delay_for(url) - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        kwargs.setdefault("timeout", self.timeout)
        try:
            log.debug("%s %s", method, url)
            return super().request(method, url, **kwargs)
        finally:
            self._last = time.monotonic()
