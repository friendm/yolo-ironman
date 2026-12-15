from __future__ import annotations

from datetime import date, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from digests import digest
from digests.models import DigestPreference
from records.contractor_pages import contractor_url
from records.models import Contractor, Permit

from . import factories

pytestmark = pytest.mark.django_db


def gc(name="Summit Ridge Homes", state="GA"):
    return Contractor.objects.create(state=state, match_key=name.upper(), name=name, phone="(404) 555-0100")


def permit(rid, contractor, **kw):
    defaults = dict(
        jurisdiction="City of Atlanta, GA", source="x", record_type="Residential New", status_date=date.today()
    )
    return Permit.objects.create(record_id=rid, contractor=contractor, **{**defaults, **kw})


def test_profile_shows_activity_without_phone_or_house_numbers(client):
    c = gc()
    permit("N1", c, address="100 MAPLE RIDGE CT", job_value=400000)
    permit("N2", c, address="102 MAPLE RIDGE CT", job_value=350000, jurisdiction="Gwinnett County (unincorporated), GA")
    permit("OLD", c, status_date=date.today() - timedelta(days=200))
    url = contractor_url(c)
    assert url == f"/contractors/ga/summit-ridge-homes-{c.pk}/"
    page = client.get(url).content.decode()
    assert "<h1>Summit Ridge Homes</h1>" in page and "2 building permits in the last 90 days" in page
    assert "$750,000" in page and "MAPLE RIDGE CT" in page and "100 MAPLE" not in page
    assert "555-0100" not in page and "noindex" not in page
    assert f"/free/?follow={c.pk}" in page


def test_wrong_slug_redirects_and_thin_pages_are_noindex(client):
    c = gc()
    permit("N1", c)
    assert client.get(f"/contractors/ga/old-name-{c.pk}/").status_code == 301
    assert 'content="noindex"' in client.get(contractor_url(c)).content.decode()
    assert client.get("/contractors/ga/nope-999999/").status_code == 404


def test_state_index_and_sitemap_list_active_contractors(client):
    busy, quiet = gc("Busy Builders"), gc("Quiet Co")
    permit("B1", busy), permit("B2", busy), permit("Q1", quiet)
    page = client.get("/contractors/ga/").content.decode()
    assert "Busy Builders" in page and "Quiet Co" not in page
    assert "Georgia" in client.get("/contractors/").content.decode()
    xml = client.get("/sitemap.xml").content.decode()
    assert contractor_url(busy) in xml and contractor_url(quiet) not in xml


def test_follow_limits_and_digest_includes_followed_permits_anywhere(client, settings):
    settings.FREE_MAX_FOLLOWS = 1
    u = factories.user("free@example.com", active=None, targets=["pools"])
    from accounts.models import User

    User.objects.filter(pk=u.pk).update(email_confirmed_at=timezone.now())
    a, b = gc("Builder A"), gc("Builder B")
    client.force_login(u)
    client.post(reverse("contractors:follow", args=[a.pk]))
    resp = client.post(reverse("contractors:follow", args=[b.pk]), follow=True)
    assert "follows up to 1 contractors" in resp.content.decode()
    pref = DigestPreference.objects.get(user=u)
    assert list(pref.contractors.all()) == [a]

    DigestPreference.objects.filter(pk=pref.pk).update(created_at=timezone.now() - timedelta(days=1))
    pref.refresh_from_db()
    permit("FAR", a, jurisdiction="City of Tampa, FL")  # other area, not a pool: still in, because followed
    permit("OTHER", b, jurisdiction="City of Tampa, FL")
    picked = {p.record_id: p.target_labels for p in digest.permits_for(pref, timezone.now())}
    assert picked == {"FAR": ["Followed contractor"]}

    client.post(reverse("contractors:follow", args=[a.pk]), {"action": "unfollow"})
    assert not pref.contractors.exists()


def test_free_signup_can_follow_from_a_profile(client):
    c = gc()
    page = client.get(f"/free/?follow={c.pk}&area=City+of+Atlanta%2C+GA").content.decode()
    assert "every new permit from <strong>Summit Ridge Homes</strong>" in page
    client.post(
        reverse("free_signup"),
        {"email": "f@example.com", "area": "City of Atlanta, GA", "targets": ["new_homes"], "follow": c.pk},
    )
    assert list(DigestPreference.objects.get(user__email="f@example.com").contractors.all()) == [c]
