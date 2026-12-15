from __future__ import annotations

from datetime import timedelta
from unittest import mock

import pytest
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from billing import stripe_sync
from billing.models import Subscription
from digests.plans import plan_for

pytestmark = pytest.mark.django_db


def activate(user, customer):
    Subscription.objects.get_or_create(user=user, defaults={"stripe_customer_id": customer})
    stripe_sync.apply_subscription({"id": f"sub_{customer}", "customer": customer, "status": "active"})


def test_ref_link_records_the_referrer_at_free_signup(client):
    referrer = User.objects.create_user(email="ref@example.com")
    code = referrer.get_referral_code()
    client.get(f"/free/?ref={code}")
    client.post(
        reverse("free_signup"), {"email": "new@example.com", "area": "City of Atlanta, GA", "targets": ["pools"]}
    )
    assert User.objects.get(email="new@example.com").referred_by == referrer


def test_unknown_or_own_code_is_ignored(client):
    client.get("/free/?ref=nobody")
    client.post(reverse("free_signup"), {"email": "x@example.com", "area": "City of Atlanta, GA", "targets": ["pools"]})
    assert User.objects.get(email="x@example.com").referred_by is None


def test_free_referrer_gets_pro_time_once_when_the_referral_subscribes(mailoutbox, settings):
    settings.STRIPE_SECRET_KEY = ""
    referrer = User.objects.create_user(email="ref@example.com")
    friend = User.objects.create_user(email="friend@example.com", referred_by=referrer)
    assert not plan_for(referrer).paid
    activate(friend, "cus_f")
    referrer.refresh_from_db()
    assert referrer.pro_until > timezone.now() + timedelta(days=29)
    assert plan_for(referrer).paid
    assert "free month" in mailoutbox[-1].subject
    until = referrer.pro_until
    activate(friend, "cus_f")  # a later update of the same subscription doesn't reward again
    referrer.refresh_from_db()
    assert referrer.pro_until == until


def test_paying_referrer_gets_stripe_credit(settings):
    settings.STRIPE_SECRET_KEY = "sk_test_x"
    settings.REFERRAL_CREDIT_CENTS = 4900
    referrer = User.objects.create_user(email="ref@example.com")
    Subscription.objects.create(user=referrer, stripe_customer_id="cus_r", status="active", started_at=timezone.now())
    friend = User.objects.create_user(email="friend@example.com", referred_by=referrer)
    with mock.patch("stripe.Customer.create_balance_transaction") as credit:
        activate(friend, "cus_f")
    credit.assert_called_once()
    assert credit.call_args.args[0] == "cus_r" and credit.call_args.kwargs["amount"] == -4900
    referrer.refresh_from_db()
    assert referrer.pro_until is None


def test_account_shows_link_and_digest_has_forward_link(client, mailoutbox):
    from . import factories

    u = factories.user("pay@example.com", active=True)
    client.force_login(u)
    page = client.get(reverse("account")).content.decode()
    u.refresh_from_db()
    assert f"/free/?ref={u.referral_code}" in page and "Refer and earn" in page

    from digests import digest
    from digests.models import DigestPreference

    DigestPreference.objects.filter(pk=u.digest.pk).update(created_at=timezone.now() - timedelta(days=1))
    factories.permit("BB-1")
    digest.send_due()
    assert f"/free/?ref={u.referral_code}" in mailoutbox[0].body
