import hashlib
import hmac
import json
import time
from unittest import mock

import pytest
import stripe
from django.conf import settings
from django.urls import reverse

from billing.models import Subscription

from . import factories

pytestmark = pytest.mark.django_db

ONE_METRO = {"tier": "metro", "metro": "atlanta"}


def stripe_obj(data):
    return stripe.StripeObject.construct_from(data, "sk_test_dummy")


def signed(client, payload: dict, secret=None):
    body = json.dumps(payload)
    ts = int(time.time())
    sig = hmac.new((secret or settings.STRIPE_WEBHOOK_SECRET).encode(), f"{ts}.{body}".encode(), hashlib.sha256)
    return client.post(
        reverse("billing:webhook"),
        data=body,
        content_type="application/json",
        HTTP_STRIPE_SIGNATURE=f"t={ts},v1={sig.hexdigest()}",
    )


def event(kind, obj):
    return {"id": "evt_1", "object": "event", "type": kind, "data": {"object": obj}}


def stripe_sub(status="active", customer="cus_1", period_end=1798761600, cancel=False):
    # Period end on the item, as current Stripe API versions report it.
    return stripe_obj(
        {
            "id": "sub_1",
            "object": "subscription",
            "customer": customer,
            "status": status,
            "cancel_at_period_end": cancel,
            "items": {"object": "list", "data": [{"current_period_end": period_end}]},
        }
    )


@pytest.fixture
def user_without_sub():
    return factories.user(active=None)


def test_subscribe_creates_customer_and_redirects_to_checkout(client, user_without_sub):
    client.force_login(user_without_sub)
    with (
        mock.patch("stripe.Customer.create", return_value=stripe_obj({"id": "cus_new"})) as cust,
        mock.patch(
            "stripe.checkout.Session.create", return_value=stripe_obj({"url": "https://checkout.stripe.test/x"})
        ) as sess,
    ):
        resp = client.post(reverse("billing:subscribe"), ONE_METRO)
    assert resp.status_code == 302 and resp.url == "https://checkout.stripe.test/x"
    assert cust.call_args.kwargs["email"] == user_without_sub.email
    kwargs = sess.call_args.kwargs
    assert kwargs["customer"] == "cus_new" and kwargs["mode"] == "subscription"
    assert kwargs["line_items"] == [{"price": "price_test_dummy", "quantity": 1}]
    assert kwargs["subscription_data"] == {"metadata": {"tier": "metro", "metro": "atlanta"}}
    assert kwargs["success_url"].startswith("https://permits.example.com/billing/success/?session_id=")
    assert Subscription.objects.get(user=user_without_sub).status == "incomplete"


def test_subscribe_reuses_existing_customer(client, user_without_sub):
    Subscription.objects.create(user=user_without_sub, stripe_customer_id="cus_old", status="canceled")
    client.force_login(user_without_sub)
    with (
        mock.patch("stripe.Customer.create") as cust,
        mock.patch("stripe.checkout.Session.create", return_value=stripe_obj({"url": "https://c.test"})) as sess,
    ):
        client.post(reverse("billing:subscribe"), ONE_METRO)
    cust.assert_not_called()
    assert sess.call_args.kwargs["customer"] == "cus_old"


def test_subscribe_when_stripe_is_down_shows_a_message(client, user_without_sub):
    client.force_login(user_without_sub)
    with (
        mock.patch("stripe.Customer.create", return_value=stripe_obj({"id": "cus_new"})),
        mock.patch("stripe.checkout.Session.create", side_effect=stripe.APIConnectionError("down")),
    ):
        resp = client.post(reverse("billing:subscribe"), ONE_METRO)
    assert resp.status_code == 200 and "couldn&#x27;t reach" in resp.content.decode()


def test_active_subscriber_skips_subscribe_page(client):
    client.force_login(factories.user(active=True))
    assert client.get(reverse("billing:subscribe")).url == reverse("account")


def test_webhook_rejects_bad_signature(client):
    resp = signed(client, event("customer.subscription.updated", {"id": "sub_1"}), secret="whsec_wrong")
    assert resp.status_code == 400


def test_webhook_syncs_subscription_from_stripe_not_from_the_payload(client, user_without_sub):
    Subscription.objects.create(user=user_without_sub, stripe_customer_id="cus_1")
    # The payload says "incomplete" but Stripe's current state is "active": the current state wins.
    payload = event("customer.subscription.updated", {"id": "sub_1", "status": "incomplete", "customer": "cus_1"})
    with mock.patch("stripe.Subscription.retrieve", return_value=stripe_sub("active")) as retrieve:
        resp = signed(client, payload)
    assert resp.status_code == 200
    retrieve.assert_called_once()
    sub = Subscription.objects.get()
    assert (sub.status, sub.stripe_subscription_id, sub.is_active) == ("active", "sub_1", True)
    assert sub.current_period_end.year == 2027


def test_webhook_checkout_completed_and_cancellation(client, user_without_sub):
    Subscription.objects.create(user=user_without_sub, stripe_customer_id="cus_1")
    completed = event(
        "checkout.session.completed", {"mode": "subscription", "subscription": "sub_1", "customer": "cus_1"}
    )
    with mock.patch("stripe.Subscription.retrieve", return_value=stripe_sub("active")):
        signed(client, completed)
    assert Subscription.objects.get().is_active
    with mock.patch("stripe.Subscription.retrieve", return_value=stripe_sub("canceled")):
        signed(client, event("customer.subscription.deleted", {"id": "sub_1", "customer": "cus_1"}))
    assert not Subscription.objects.get().is_active


def test_webhook_ignores_unrelated_events(client):
    with mock.patch("stripe.Subscription.retrieve") as retrieve:
        assert signed(client, event("invoice.paid", {"id": "in_1"})).status_code == 200
    retrieve.assert_not_called()


def test_webhook_for_unknown_customer_is_acknowledged(client):
    with mock.patch("stripe.Subscription.retrieve", return_value=stripe_sub(customer="cus_unknown")):
        assert signed(client, event("customer.subscription.created", {"id": "sub_1"})).status_code == 200
    assert not Subscription.objects.exists()


def test_success_page_syncs_only_the_users_own_session(client, user_without_sub):
    Subscription.objects.create(user=user_without_sub, stripe_customer_id="cus_1")
    client.force_login(user_without_sub)
    other = stripe_obj({"id": "cs_1", "customer": "cus_someone_else", "subscription": "sub_9"})
    with (
        mock.patch("stripe.checkout.Session.retrieve", return_value=other),
        mock.patch("stripe.Subscription.retrieve") as r,
    ):
        resp = client.get(reverse("billing:success") + "?session_id=cs_1")
    r.assert_not_called()
    assert resp.status_code == 200 and Subscription.objects.get().status == "incomplete"

    mine = stripe_obj({"id": "cs_2", "customer": "cus_1", "subscription": "sub_1"})
    with (
        mock.patch("stripe.checkout.Session.retrieve", return_value=mine),
        mock.patch("stripe.Subscription.retrieve", return_value=stripe_sub("active")),
    ):
        resp = client.get(reverse("billing:success") + "?session_id=cs_2")
    assert "You're subscribed" in resp.content.decode()


def test_portal_redirects_to_stripe(client):
    u = factories.user(active=True)
    client.force_login(u)
    with mock.patch(
        "stripe.billing_portal.Session.create", return_value=stripe_obj({"url": "https://portal.test"})
    ) as p:
        resp = client.post(reverse("billing:portal"))
    assert resp.url == "https://portal.test"
    assert p.call_args.kwargs["customer"] == f"cus_{u.pk}"
