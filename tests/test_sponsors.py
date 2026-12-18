from __future__ import annotations

from datetime import timedelta

import pytest
from django.utils import timezone

from accounts.models import User
from digests import digest
from digests.models import DigestPreference
from sponsors import placement
from sponsors.models import Sponsor, SponsorDay

from . import factories

pytestmark = pytest.mark.django_db


def sponsor(company="Acme Rentals", **kw):
    today = timezone.localdate()
    defaults = dict(
        contact_email="ads@example.com",
        headline="Dumpsters delivered tomorrow",
        body="10 to 40 yard roll-offs across metro Atlanta.",
        link_url="https://acme.example/dumpsters",
        starts_on=today - timedelta(days=1),
        ends_on=today + timedelta(days=30),
        status=Sponsor.APPROVED,
    )
    return Sponsor.objects.create(company=company, **{**defaults, **kw})


def free_user(email="free@example.com", **pref):
    u = factories.user(email, active=None, **pref)
    User.objects.filter(pk=u.pk).update(email_confirmed_at=timezone.now())
    DigestPreference.objects.filter(pk=u.digest.pk).update(created_at=timezone.now() - timedelta(days=1))
    return User.objects.get(pk=u.pk)


def test_pick_prefers_targeted_sponsors_and_rotates_by_impressions():
    general = sponsor("General Co")
    atl = sponsor("Atlanta Co", areas=["City of Atlanta"])
    sponsor("Tampa Co", areas=["City of Tampa"])
    sponsor("Paused Co", status=Sponsor.PAUSED)
    sponsor("Old Co", ends_on=timezone.localdate() - timedelta(days=1))
    assert placement.pick(["City of Atlanta"], ["new_homes"]) == atl
    assert placement.pick(["Gwinnett"], ["new_homes"]) == general
    atl2 = sponsor("Atlanta Two", areas=["City of Atlanta"])
    placement.record_impression(atl)
    assert placement.pick(["City of Atlanta"], []) == atl2  # shown least today


def test_free_digest_carries_one_sponsor_and_counts_it(mailoutbox):
    s = sponsor(targets=["new_homes"])
    free_user(targets=["new_homes"])
    paid = factories.user("pro@example.com", active=True)
    DigestPreference.objects.filter(pk=paid.digest.pk).update(created_at=timezone.now() - timedelta(days=1))
    factories.permit("NEW-1", record_type="Residential New")
    assert digest.send_due(now=factories.next_monday())["sent"] == 2  # free digests go out on Mondays
    by_to = {m.to[0]: m for m in mailoutbox}
    free_mail = by_to["free@example.com"]
    assert "Sponsored by Acme Rentals" in free_mail.body and "Dumpsters delivered tomorrow" in free_mail.body
    assert "/s/" in free_mail.body and "acme.example" not in free_mail.body  # tracked link, not the raw URL
    assert "Sponsored" not in by_to["pro@example.com"].body  # Pro has no sponsors
    assert SponsorDay.objects.get(sponsor=s).impressions == 1


def test_click_counts_then_redirects_to_the_stored_link(client):
    s = sponsor()
    path = placement.click_url(s).split("://", 1)[1].split("/", 1)[1]
    resp = client.get("/" + path)
    assert resp.status_code == 302 and resp["Location"] == "https://acme.example/dumpsters"
    assert SponsorDay.objects.get(sponsor=s).clicks == 1
    assert client.get("/s/forged/").status_code == 404


def test_report_page_shows_totals(client):
    s = sponsor()
    placement.record_impression(s)
    placement.record_impression(s)
    SponsorDay.bump(s, timezone.localdate(), "clicks")
    path = "/" + placement.report_url(s).split("://", 1)[1].split("/", 1)[1]
    page = client.get(path).content.decode()
    assert "Acme Rentals" in page and "50.0%" in page and 'name="robots" content="noindex"' in page
    assert client.get("/sponsors/report/forged/").status_code == 404


def test_tradesbio_fills_the_slot_when_no_sponsor_fits(mailoutbox, settings):
    settings.TRADESBIO_URL = "https://tradesbio.com"
    free_user(targets=["new_homes"])
    paid = factories.user("pro@example.com", active=True)
    DigestPreference.objects.filter(pk=paid.digest.pk).update(created_at=timezone.now() - timedelta(days=1))
    factories.permit("NEW-1", record_type="Residential New")
    assert digest.send_due(now=factories.next_monday())["sent"] == 2
    by_to = {m.to[0]: m for m in mailoutbox}
    free_mail = by_to["free@example.com"]
    assert "Sponsored by TradesBio" in free_mail.body
    assert "https://tradesbio.com/?utm_source=newpulls&utm_medium=email&utm_campaign=digest" in free_mail.body
    html = free_mail.alternatives[0][0]
    assert "Sponsored · TradesBio" in html and "Make your free page" in html
    assert "TradesBio" not in by_to["pro@example.com"].body  # Pro has no sponsors
    assert not SponsorDay.objects.exists()


def test_a_paying_sponsor_beats_tradesbio(mailoutbox, settings):
    settings.TRADESBIO_URL = "https://tradesbio.com"
    sponsor()
    free_user(targets=["new_homes"])
    factories.permit("NEW-1", record_type="Residential New")
    digest.send_due(now=factories.next_monday())
    assert "Acme Rentals" in mailoutbox[0].body and "TradesBio" not in mailoutbox[0].body


def test_tradesbio_ad_can_be_turned_off(mailoutbox, settings):
    settings.TRADESBIO_URL = ""
    free_user(targets=["new_homes"])
    factories.permit("NEW-1", record_type="Residential New")
    digest.send_due(now=factories.next_monday())
    assert "Sponsored" not in mailoutbox[0].body
