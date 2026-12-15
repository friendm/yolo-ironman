from datetime import date
from unittest import mock

import pytest
import requests

from permits import accela, http
from permits.models import Permit


def response(status=200, text="", kind="text/plain"):
    r = requests.Response()
    r.status_code, r._content, r.headers["content-type"] = status, text.encode(), kind
    return r


def session_with(robots: requests.Response):
    s = http.PoliteSession()
    calls = []

    def fake(self, method, url, **kw):
        calls.append(url)
        return robots if url.endswith("/robots.txt") else response(text="ok")

    return s, calls, mock.patch.object(requests.Session, "request", fake)


def test_never_faster_than_a_second_and_says_who_it_is():
    s = http.PoliteSession(delay=0.1)
    assert s.delay == http.MIN_DELAY
    assert http.BOT_NAME in s.headers["User-Agent"]


def test_robots_disallow_is_obeyed_and_read_once_per_host():
    s, calls, patch = session_with(response(text="User-agent: *\nDisallow: /private/\n"))
    with patch, mock.patch("time.sleep"):
        assert s.get("https://example.gov/data").text == "ok"
        with pytest.raises(http.RobotsDisallowed):
            s.get("https://example.gov/private/x")
        s.get("https://example.gov/more")
    assert calls.count("https://example.gov/robots.txt") == 1


def test_crawl_delay_slows_requests_to_that_host():
    s, _, patch = session_with(response(text="User-agent: *\nCrawl-delay: 5\n"))
    with patch, mock.patch("time.sleep") as sleep:
        s.get("https://example.gov/a")
        s.get("https://example.gov/b")
    assert sleep.call_args.args[0] > 4


def test_missing_or_forbidden_robots_allows_everything():
    for status in (404, 403):
        s, _, patch = session_with(response(status=status))
        with patch, mock.patch("time.sleep"):
            assert s.get("https://example.gov/x").text == "ok"


def test_robots_server_error_means_dont_crawl_now():
    s, _, patch = session_with(response(status=503))
    with patch, mock.patch("time.sleep"), pytest.raises(http.RobotsDisallowed):
        s.get("https://example.gov/x")


def test_known_permits_detail_pages_are_not_read_again():
    source = accela.AccelaSource(key="t", jurisdiction="T", agency="T", detail_pages=True)
    found = [Permit(source="t", jurisdiction="T", record_id=r) for r in ("OLD-1", "NEW-1")]
    with (
        mock.patch.object(accela, "_by_day", lambda client, since, until: iter(found)),
        mock.patch.object(accela, "_add_details") as details,
    ):
        got = list(accela.fetch(source, date(2026, 1, 1), date(2026, 1, 2), session=mock.Mock(), known={"OLD-1"}))
    assert [p.record_id for p in got] == ["OLD-1", "NEW-1"]
    assert [c.args[1].record_id for c in details.call_args_list] == ["NEW-1"]
