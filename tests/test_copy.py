"""The site promises what the free plan actually does: weekly emails from permits pulled daily."""

from __future__ import annotations

import re

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


def _text(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


@pytest.mark.parametrize("name", ["home", "free_signup", "marketing:reddit"])
def test_free_only_pages_promise_weekly_and_premium_coming_soon(client, settings, name):
    settings.PRO_ENABLED = False
    html = client.get(reverse(name)).content.decode()
    text = _text(html)
    assert "coming soon with Premium" in text or "Coming soon" in text
    assert "Daily digest, every morning" not in text or "Coming soon" in text
    assert "daily with contractor phone numbers" not in html


def test_home_says_pulled_daily_emailed_monday(client, settings):
    settings.PRO_ENABLED = False
    html = client.get("/").content.decode()
    assert "Pulled daily, emailed free every Monday." in html
    assert "every Monday email you the week" in html
    assert "Premium" in html and "Coming soon" in html


@pytest.mark.parametrize("name", ["home", "free_signup", "marketing:terms"])
def test_paid_tier_is_called_premium(client, settings, name):
    settings.PRO_ENABLED = True
    text = _text(client.get(reverse(name)).content.decode())
    assert "Premium" in text
    assert not re.search(r"\bPro\b", text)
