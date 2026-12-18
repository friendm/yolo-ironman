from __future__ import annotations

from datetime import timedelta
from unittest import mock

import pytest
from django.urls import reverse
from django.utils import timezone

from sponsors.models import Sponsor

from .test_billing import event, signed, stripe_obj

pytestmark = pytest.mark.django_db


def order(client, **kw):
    data = {
        "company": "Acme Rentals",
        "contact_email": "ads@acme.example",
        "headline": "Dumpsters delivered tomorrow",
        "body": "10 to 40 yard roll-offs.",
        "link_url": "https://acme.example",
        "link_text": "Book one",
        "starts_on": (timezone.localdate() + timedelta(days=3)).isoformat(),
        "weeks": "4",
        "area": "City of Atlanta, GA",
        "targets": ["job_site"],
        **kw,
    }
    return client.post(reverse("sponsors:advertise"), data)


def test_order_creates_a_pending_sponsor_and_goes_to_stripe(client, settings):
    settings.STRIPE_SECRET_KEY = "sk_test_x"
    settings.SPONSOR_WEEKLY_PRICE_CENTS = 15000
    session = stripe_obj({"id": "cs_1", "url": "https://checkout.stripe.test/pay"})
    with mock.patch("stripe.checkout.Session.create", return_value=session) as create:
        resp = order(client)
    assert resp.status_code == 302 and resp.url == "https://checkout.stripe.test/pay"
    s = Sponsor.objects.get()
    assert (s.status, s.price_cents, s.areas, s.targets) == ("pending", 60000, ["City of Atlanta, GA"], ["job_site"])
    assert (s.ends_on - s.starts_on).days == 27 and s.stripe_session_id == "cs_1"
    kwargs = create.call_args.kwargs
    assert kwargs["mode"] == "payment" and kwargs["line_items"][0]["price_data"]["unit_amount"] == 60000
    assert kwargs["metadata"] == {"sponsor_id": str(s.pk)}


def test_paid_webhook_marks_paid_and_emails_sponsor_and_reviewer(client, settings, mailoutbox):
    settings.STRIPE_SECRET_KEY = "sk_test_x"
    settings.SPONSOR_REVIEW_EMAIL = "review@example.com"
    today = timezone.localdate()
    s = Sponsor.objects.create(
        company="Acme",
        contact_email="ads@acme.example",
        headline="H",
        body="B",
        link_url="https://acme.example",
        starts_on=today,
        ends_on=today + timedelta(days=6),
        stripe_session_id="cs_1",
        price_cents=15000,
    )
    paid = stripe_obj({"id": "cs_1", "mode": "payment", "payment_status": "paid"})
    with mock.patch("stripe.checkout.Session.retrieve", return_value=paid):
        resp = signed(client, event("checkout.session.completed", {"id": "cs_1", "mode": "payment"}))
        signed(client, event("checkout.session.completed", {"id": "cs_1", "mode": "payment"}))  # retried
    assert resp.status_code == 200
    s.refresh_from_db()
    assert s.paid_at is not None and s.status == "pending"  # still needs approval
    assert sorted(m.to[0] for m in mailoutbox) == ["ads@acme.example", "review@example.com"]  # once each
    assert "/sponsors/report/" in mailoutbox[0].body


def test_unpaid_session_changes_nothing(client, settings):
    settings.STRIPE_SECRET_KEY = "sk_test_x"
    today = timezone.localdate()
    s = Sponsor.objects.create(
        company="Acme",
        contact_email="a@b.example",
        headline="H",
        body="B",
        link_url="https://a.example",
        starts_on=today,
        ends_on=today,
        stripe_session_id="cs_2",
    )
    unpaid = stripe_obj({"id": "cs_2", "mode": "payment", "payment_status": "unpaid"})
    with mock.patch("stripe.checkout.Session.retrieve", return_value=unpaid):
        client.get(reverse("sponsors:thanks") + "?session_id=cs_2")
    s.refresh_from_db()
    assert s.paid_at is None


def test_full_slots_and_bad_dates_are_refused(client, settings):
    settings.SPONSOR_MAX_PER_SLOT = 1
    today = timezone.localdate()
    Sponsor.objects.create(
        company="Booked",
        contact_email="a@b.example",
        headline="H",
        body="B",
        link_url="https://a.example",
        starts_on=today,
        ends_on=today + timedelta(days=60),
        status=Sponsor.APPROVED,
        areas=["City of Atlanta, GA"],
    )
    resp = order(client)
    assert "fully booked" in resp.content.decode() and Sponsor.objects.count() == 1
    settings.STRIPE_SECRET_KEY = "sk_test_x"
    session = stripe_obj({"id": "cs_9", "url": "https://checkout.stripe.test/pay"})
    with mock.patch("stripe.checkout.Session.create", return_value=session):
        resp = order(client, area="City of Tampa, FL")  # another area is free
    assert resp.status_code == 302 and Sponsor.objects.filter(company="Acme Rentals").count() == 1
    resp = order(client, starts_on=(today - timedelta(days=1)).isoformat(), area="")
    assert "from today on" in resp.content.decode()
    resp = order(client, weeks="99", area="")
    assert "up to 12 weeks" in resp.content.decode()


def test_advertise_page_shows_audience(client):
    from accounts.models import User
    from digests.models import DigestPreference

    u = User.objects.create_user(email="f@example.com")
    User.objects.filter(pk=u.pk).update(email_confirmed_at=timezone.now())
    DigestPreference.objects.create(user=u, jurisdictions=["City of Atlanta, GA"], targets=["new_homes"])
    page = client.get(reverse("sponsors:advertise")).content.decode()
    assert "Advertise to the people pulling permits" in page and "$150 a week" in page
    assert "<td>City of Atlanta, GA</td><td>1</td>" in page


def test_preview_shows_the_ad_without_saving_or_paying(client):
    with mock.patch("stripe.checkout.Session.create") as create:
        resp = order(client, action="preview", headline="Roll-offs by 7 AM", body="Builder accounts on net-30.")
    page = resp.content.decode()
    assert resp.status_code == 200 and not create.called and Sponsor.objects.count() == 0
    assert "Roll-offs by 7 AM" in page and "Builder accounts on net-30." in page and "Continue to payment" in page
    assert "js/ad-preview.js" in page and "<script>" not in page  # live preview from a static file


def test_staff_preview_is_the_real_email_and_test_email_action(client, mailoutbox):
    from accounts.models import User

    today = timezone.localdate()
    s = Sponsor.objects.create(
        company="Acme",
        contact_email="a@b.example",
        headline="Dumpsters <today>",
        body="B & C",
        link_url="https://acme.example",
        starts_on=today,
        ends_on=today,
        areas=["City of Atlanta, GA"],
    )
    url = reverse("sponsors:email_preview", args=[s.pk])
    assert client.get(url).status_code == 302  # staff only
    staff = User.objects.create_user(
        email="staff@example.com", password="x-long-pass-1", is_staff=True, is_superuser=True
    )
    client.force_login(staff)
    resp = client.get(url)
    html = resp.content.decode()
    assert "Sponsored · Acme" in html and "Dumpsters &lt;today&gt;" in html and "B &amp; C" in html
    assert (
        "style-src 'unsafe-inline'" in resp["Content-Security-Policy"]
        and "script-src" not in resp["Content-Security-Policy"]
    )

    from django.contrib.admin.sites import site

    from sponsors.admin import SponsorAdmin

    admin = SponsorAdmin(Sponsor, site)
    request = mock.Mock(user=staff)
    with mock.patch.object(admin, "message_user"):
        admin.send_test(request, Sponsor.objects.filter(pk=s.pk))
    assert mailoutbox[-1].to == ["staff@example.com"] and "Sponsored · Acme" in mailoutbox[-1].alternatives[0][0]


def test_link_without_https_is_accepted_and_other_schemes_are_not(client, settings):
    settings.STRIPE_SECRET_KEY = "sk_test_x"
    page = client.get(reverse("sponsors:advertise")).content.decode()
    assert 'type="url"' not in page  # browsers would block "acme.example" before it reaches the server
    session = stripe_obj({"id": "cs_2", "url": "https://checkout.stripe.test/pay"})
    with mock.patch("stripe.checkout.Session.create", return_value=session):
        assert order(client, link_url="acme.example/offer").status_code == 302
    assert Sponsor.objects.get().link_url == "https://acme.example/offer"
    for bad in ("javascript:alert(1)", "ftp://acme.example", "not a link"):
        assert order(client, link_url=bad).status_code == 200  # the form again, with an error
    assert Sponsor.objects.count() == 1


def test_advertising_can_be_switched_off(client, settings):
    settings.ADVERTISE_ENABLED = False
    assert client.get(reverse("sponsors:advertise")).status_code == 404
    assert client.post(reverse("sponsors:advertise"), {}).status_code == 404
    home = client.get("/").content.decode()
    assert "/advertise/" not in home and "Sponsored" not in home and "sponsor message" not in home
    settings.ADVERTISE_ENABLED = True
    home = client.get("/").content.decode()
    assert "/advertise/" in home
