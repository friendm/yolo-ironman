from __future__ import annotations

import re
from datetime import timedelta

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from billing.models import Subscription
from marketing.tracking import OPT_OUT_COOKIE

pytestmark = pytest.mark.django_db

ADS = {"GOOGLE_ADS_ID": "AW-123", "GOOGLE_ADS_SIGNUP_LABEL": "sIgN", "GOOGLE_ADS_PRO_LABEL": "pRo"}


def configure(settings, **extra):
    for k, v in {**ADS, **extra}.items():
        setattr(settings, k, v)


def test_no_tag_without_an_ads_id(client, settings):
    settings.GOOGLE_ADS_ID = ""
    page = client.get("/").content.decode()
    assert "ads.js" not in page and "googletagmanager" not in page


def test_tag_loads_from_a_static_file_with_the_id(client, settings):
    configure(settings)
    page = client.get("/").content.decode()
    assert re.search(r'<script src="[^"]*js/ads\.js" data-ads-id="AW-123" data-ga-id="" defer>', page)
    assert "<script>" not in page  # no inline script; the CSP forbids it


def test_gpc_and_opt_out_cookie_switch_the_tag_off(client, settings):
    configure(settings)
    assert "ads.js" not in client.get("/", HTTP_SEC_GPC="1").content.decode()
    resp = client.post(reverse("marketing:opt_out"))
    assert resp.cookies[OPT_OUT_COOKIE].value == "1"
    assert "ads.js" not in client.get("/").content.decode()
    client.post(reverse("marketing:opt_out"), {"action": "opt_in"})
    assert "ads.js" in client.get("/").content.decode()


def test_ad_click_is_saved_on_the_new_account_and_signup_converts_once(client, settings, mailoutbox):
    configure(settings)
    client.get("/?gclid=Cj0KCQ&utm_source=google&utm_campaign=atl-leads")
    client.get("/?utm_source=newsletter")  # a later visit doesn't replace the ad click
    client.post(
        reverse("free_signup"), {"email": "ad@example.com", "area": "City of Atlanta, GA", "targets": ["new_homes"]}
    )
    user = User.objects.get(email="ad@example.com")
    assert user.attribution["gclid"] == "Cj0KCQ" and user.attribution["utm_campaign"] == "atl-leads"
    assert "click_at" in user.attribution

    link = re.search(r"/free/confirm/\S+/", mailoutbox[0].body).group(0)
    first = client.get(link).content.decode()
    assert f'<meta name="ads-conversion" content="AW-123/sIgN" data-transaction="signup-{user.pk}">' in first
    again = client.get(link).content.decode()
    assert "ads-conversion" not in again  # confirming twice isn't a second signup


def test_pro_success_page_reports_value_and_dedupes_by_session(client, settings):
    from unittest import mock

    configure(settings, PRO_CONVERSION_VALUE=49.0)
    u = User.objects.create_user(email="p@example.com", password="x-long-pass-123")
    Subscription.objects.create(user=u, stripe_customer_id="cus_1", status="active")
    client.force_login(u)
    with mock.patch("billing.stripe_sync.sync_checkout_session"):
        page = client.get(reverse("billing:success") + "?session_id=cs_9").content.decode()
    assert 'content="AW-123/pRo" data-value="49.0" data-currency="USD" data-transaction="cs_9"' in page


def test_privacy_pages(client):
    assert "Do Not Sell or Share My Personal Information" in client.get(reverse("marketing:privacy")).content.decode()
    page = client.get(reverse("marketing:opt_out"), HTTP_SEC_GPC="1").content.decode()
    assert "Global Privacy Control" in page
    assert "Do Not Sell or Share My Info" in client.get("/").content.decode()  # footer link


def test_offline_conversion_export(tmp_path, settings):
    settings.GOOGLE_ADS_PRO_CONVERSION_NAME = "Pro subscription"
    settings.PRO_CONVERSION_VALUE = 49.0
    now = timezone.now()
    clicked = User.objects.create_user(
        email="c@example.com", attribution={"gclid": "G1", "click_at": (now - timedelta(days=3)).isoformat()}
    )
    Subscription.objects.create(user=clicked, stripe_customer_id="cus_a", status="active", started_at=now)
    organic = User.objects.create_user(email="o@example.com")
    Subscription.objects.create(user=organic, stripe_customer_id="cus_b", status="active", started_at=now)
    stale = User.objects.create_user(
        email="s@example.com", attribution={"gclid": "OLD", "click_at": (now - timedelta(days=120)).isoformat()}
    )
    Subscription.objects.create(user=stale, stripe_customer_id="cus_c", status="active", started_at=now)
    out = tmp_path / "conv.csv"
    call_command("export_ad_conversions", "-o", str(out))
    lines = out.read_text().splitlines()
    assert lines[0] == "Google Click ID,Conversion Name,Conversion Time,Conversion Value,Conversion Currency"
    assert len(lines) == 2 and lines[1].startswith("G1,Pro subscription,") and lines[1].endswith(",49.00,USD")


def test_subscription_start_is_recorded_once():
    from billing import stripe_sync

    u = User.objects.create_user(email="s2@example.com")
    sub = Subscription.objects.create(user=u, stripe_customer_id="cus_s", status="incomplete")
    payload = {"id": "sub_1", "customer": "cus_s", "status": "active", "items": {"data": []}}
    stripe_sync.apply_subscription(payload)
    sub.refresh_from_db()
    first = sub.started_at
    assert first is not None
    stripe_sync.apply_subscription(payload)
    sub.refresh_from_db()
    assert sub.started_at == first


def test_google_analytics_loads_with_its_own_id(client, settings):
    settings.GOOGLE_ADS_ID = ""
    settings.GOOGLE_ANALYTICS_ID = "G-NPTEST123"
    html = client.get(reverse("home")).content.decode()
    assert 'data-ga-id="G-NPTEST123"' in html and 'data-ads-id=""' in html
    assert "ads-conversion" not in html
    # The same opt-outs as the ad tag.
    assert "G-NPTEST123" not in client.get(reverse("home"), HTTP_SEC_GPC="1").content.decode()
    settings.GOOGLE_ANALYTICS_ID = ""
    assert "ads.js" not in client.get(reverse("home")).content.decode()


def test_csp_lists_each_google_host_once():
    from config.settings import _csp_hosts

    assert _csp_hosts(" https://a https://b", " https://b https://c") == " https://a https://b https://c"


def test_tag_manager_loads_on_every_page_unless_opted_out(client):
    response = client.get(reverse("home"))
    assert "js/gtm.js" in response.content.decode()
    assert "script-src 'self' https://www.googletagmanager.com" in response["Content-Security-Policy"]
    assert "gtm.js" not in client.get(reverse("home"), HTTP_SEC_GPC="1").content.decode()
    client.post(reverse("marketing:opt_out"))
    assert "gtm.js" not in client.get(reverse("home")).content.decode()
