import importlib

import pytest
from django.urls import reverse

from accounts.models import User

from .test_free_plan import confirm_link, signup

pytestmark = pytest.mark.django_db

PIXEL = "a2_test123"


def test_no_pixel_without_an_id(client, settings):
    settings.REDDIT_PIXEL_ID = ""
    page = client.get("/").content.decode()
    assert "reddit.js" not in page and "redditstatic" not in client.get("/").headers["Content-Security-Policy"]


def test_pixel_loads_with_an_id_and_honours_opt_outs(client, settings):
    settings.REDDIT_PIXEL_ID = PIXEL
    page = client.get(reverse("marketing:reddit")).content.decode()
    assert f'data-pixel-id="{PIXEL}"' in page
    assert "Reddit" in client.get(reverse("marketing:privacy")).content.decode()
    assert "reddit.js" not in client.get("/", HTTP_SEC_GPC="1").content.decode()
    client.cookies["ads_opt_out"] = "1"
    assert "reddit.js" not in client.get("/").content.decode()


def test_signup_is_reported_once_on_the_confirmation_page(client, settings, mailoutbox):
    settings.REDDIT_PIXEL_ID = PIXEL
    signup(client)
    link = confirm_link(mailoutbox[0])
    page = client.get(link[link.index("/free/") :]).content.decode()
    user = User.objects.get(email="new@example.com")
    assert f'<meta name="reddit-event" content="SignUp" data-conversion-id="signup-{user.pk}">' in page
    # Shown once: the next page doesn't report it again.
    assert "reddit-event" not in client.get("/").content.decode()


def test_csp_allows_reddit_only_when_the_pixel_is_on(monkeypatch):
    import config.settings as s

    monkeypatch.setenv("REDDIT_PIXEL_ID", PIXEL)
    csp = importlib.reload(s).CONTENT_SECURITY_POLICY
    script = next(d for d in csp.split("; ") if d.startswith("script-src"))
    connect = next(d for d in csp.split("; ") if d.startswith("connect-src"))
    assert "https://www.redditstatic.com" in script and "https://alb.reddit.com" in connect
    monkeypatch.delenv("REDDIT_PIXEL_ID")
    assert "reddit" not in importlib.reload(s).CONTENT_SECURITY_POLICY
