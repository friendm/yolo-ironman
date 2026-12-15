from datetime import timedelta
from unittest import mock

import pytest
from django.urls import reverse
from django.utils import timezone

from billing import stripe_sync
from billing.models import Subscription
from digests import digest
from digests.forms import PreferenceForm
from digests.plans import plan_for
from permits import metros
from permits.sources import SOURCES, daily_sources
from records.models import Contractor

from . import factories

pytestmark = pytest.mark.django_db

ATL = "City of Atlanta, GA"
GWINNETT = "Gwinnett County (unincorporated), GA"
TAMPA = "City of Tampa, FL"


def test_every_source_is_in_exactly_one_metro():
    listed = [s for m in metros.METROS.values() for s in m.sources]
    assert len(listed) == len(set(listed))
    assert set(listed) <= set(SOURCES)
    assert set(daily_sources()) <= set(listed)


def test_jurisdictions_map_to_metros_including_regional_rows():
    factories.permit("M-1", jurisdiction="City of Charlotte, NC", source="mecklenburg_arcgis")
    assert metros.metro_of(ATL) == metros.metro_of(GWINNETT) == "atlanta"
    assert metros.metro_of("City of Charlotte, NC") == "charlotte"
    assert metros.metro_of("Nowhere, ZZ") is None
    assert metros.guess([ATL, GWINNETT, TAMPA]) == "atlanta"


def pro(metro="atlanta", tier=Subscription.ONE_METRO, **kw):
    user = factories.user(**kw)
    user.subscription.tier = tier
    user.subscription.save()
    user.pro_metro = metro
    user.save()
    return user


def test_plan_scope():
    assert plan_for(pro()).metro == "atlanta"
    assert plan_for(pro(email="all@example.com", tier=Subscription.ALL_METROS)).metro is None
    # Subscribed before per-metro pricing: no metro on file, every metro.
    assert plan_for(pro(email="old@example.com", metro="")).metro is None
    referred = factories.user(email="ref@example.com", active=None)
    referred.pro_until, referred.pro_metro = timezone.now() + timedelta(days=5), "tampa"
    referred.save()
    assert plan_for(referred).metro == "tampa"


def test_one_metro_digest_leaves_out_other_metros_and_their_followed_permits():
    user = pro(jurisdictions=[ATL, TAMPA])
    pref = user.digest
    pref.created_at = timezone.now() - timedelta(days=1)
    pref.save()
    roofer = Contractor.objects.create(name="Acme Roofing", match_key="acme roofing", state="FL")
    pref.contractors.add(roofer)
    factories.permit("A-1", jurisdiction=ATL)
    factories.permit("T-1", jurisdiction=TAMPA, source="tampa_accela", contractor=roofer)
    got = [p.record_id for p in digest.permits_for(pref, timezone.now())]
    assert got == ["A-1"]

    pref.user.subscription.tier = Subscription.ALL_METROS
    pref.user.subscription.save()
    got = [p.record_id for p in digest.permits_for(pref, timezone.now(), plan_for(pref.user))]
    assert got == ["A-1", "T-1"]


def test_preference_form_offers_only_the_metros_areas():
    factories.permit("A-1", jurisdiction=ATL)
    factories.permit("T-1", jurisdiction=TAMPA, source="tampa_accela")
    user = pro()
    form = PreferenceForm(plan=plan_for(user))
    offered = {value for _, group in form.fields["jurisdictions"].choices for value, _ in group}
    assert ATL in offered and GWINNETT in offered and TAMPA not in offered
    assert "Atlanta metro" in form.fields["jurisdictions"].help_text


def test_checkout_needs_a_metro_and_offers_every_metro_when_priced(client, settings):
    user = factories.user(active=None)
    client.force_login(user)
    resp = client.post(reverse("billing:subscribe"), {"tier": "metro"})
    assert resp.status_code == 200 and "Choose the metro you cover" in resp.content.decode()
    assert "Every metro" not in resp.content.decode()

    settings.STRIPE_PRICE_ID_ALL = "price_all"
    with (
        mock.patch("stripe.Customer.create", return_value={"id": "cus_x"}),
        mock.patch("stripe.checkout.Session.create", return_value={"url": "https://stripe.test/c"}) as sess,
    ):
        resp = client.post(reverse("billing:subscribe"), {"tier": "all", "metro": "tampa"})
    assert resp.url == "https://stripe.test/c"
    assert sess.call_args.kwargs["line_items"] == [{"price": "price_all", "quantity": 1}]
    user.refresh_from_db()
    assert user.pro_metro == ""


def test_checkout_defaults_to_the_metro_of_my_areas(client):
    user = factories.user(active=None, jurisdictions=[GWINNETT])
    client.force_login(user)
    resp = client.get(reverse("billing:subscribe"))
    assert resp.context["form"].initial["metro"] == "atlanta"
    assert "What's in each metro" in resp.content.decode()


def test_subscription_tier_follows_the_stripe_price(settings):
    settings.STRIPE_PRICE_ID_ALL = "price_all"
    user = factories.user(active=None)
    Subscription.objects.create(user=user, stripe_customer_id="cus_t")

    def stripe_sub(price):
        return {"id": "sub_1", "customer": "cus_t", "status": "active", "items": {"data": [{"price": {"id": price}}]}}

    assert stripe_sync.apply_subscription(stripe_sub("price_all")).tier == Subscription.ALL_METROS
    assert stripe_sync.apply_subscription(stripe_sub("price_test_dummy")).tier == Subscription.ONE_METRO


def test_change_metro_prunes_areas_and_waits_between_changes(client):
    factories.permit("T-1", jurisdiction=TAMPA, source="tampa_accela")
    user = pro(jurisdictions=[ATL, TAMPA])
    client.force_login(user)
    assert "Covers the <strong>Atlanta</strong> metro" in client.get(reverse("account")).content.decode()

    resp = client.post(reverse("billing:change_metro"), {"metro": "tampa"})
    assert resp.url == reverse("digests:preferences")
    user.refresh_from_db()
    assert user.pro_metro == "tampa" and user.digest.jurisdictions == [TAMPA]

    client.post(reverse("billing:change_metro"), {"metro": "atlanta"})
    user.refresh_from_db()
    assert user.pro_metro == "tampa"  # too soon

    user.pro_metro_changed_at = timezone.now() - timedelta(days=31)
    user.save()
    client.post(reverse("billing:change_metro"), {"metro": "atlanta"})
    user.refresh_from_db()
    assert user.pro_metro == "atlanta" and user.digest.jurisdictions == []


def test_free_and_all_metro_users_cant_change_metro(client):
    free = factories.user(active=None)
    client.force_login(free)
    client.post(reverse("billing:change_metro"), {"metro": "tampa"})
    free.refresh_from_db()
    assert free.pro_metro == ""


def test_export_is_limited_to_the_metro(client):
    factories.permit("A-1", jurisdiction=ATL)
    factories.permit("T-1", jurisdiction=TAMPA, source="tampa_accela")
    user = pro(jurisdictions=[ATL, TAMPA])
    client.force_login(user)
    body = b"".join(client.get(reverse("digests:export")).streaming_content).decode()
    assert "A-1" in body and "T-1" not in body
