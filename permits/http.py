"""A polite HTTP session: a fixed User-Agent, retries with backoff, and a delay between requests."""

from __future__ import annotations

import logging
import time

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

log = logging.getLogger(__name__)

USER_AGENT = "Mozilla/5.0 (compatible; permit-research/0.1)"


class PoliteSession(requests.Session):
    """A requests.Session that waits `delay` seconds between requests and retries transient errors."""

    def __init__(self, delay: float = 1.0, timeout: float = 120.0, retries: int = 4):
        super().__init__()
        self.delay = delay
        self.timeout = timeout
        self._last = 0.0
        self.headers["User-Agent"] = USER_AGENT
        retry = Retry(
            total=retries,
            backoff_factor=2,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=None,  # ASP.NET postbacks are POSTs; retry them too.
        )
        adapter = HTTPAdapter(max_retries=retry)
        self.mount("https://", adapter)
        self.mount("http://", adapter)

    def request(self, method, url, **kwargs):  # type: ignore[override]
        wait = self._last + self.delay - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        kwargs.setdefault("timeout", self.timeout)
        try:
            log.debug("%s %s", method, url)
            return super().request(method, url, **kwargs)
        finally:
            self._last = time.monotonic()
