from __future__ import annotations

import re
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from digests import digest
from digests.models import DigestPreference
from records.models import Contractor, Permit

from . import factories

pytestmark = pytest.mark.django_db


def confirm_link(mail) -> str:
    return re.search(r"https?://\S+/free/confirm/\S+/", mail.body).group(0)


def signup(client, email="new@example.com", targets=("new_homes",)):
    return client.post(
        reverse("free_signup"), {"email": email, "area": "City of Atlanta, GA", "targets": list(targets)}
    )


def test_free_signup_confirms_by_email_and_signs_in(client, mailoutbox):
    resp = signup(client, "New@Example.com")
    assert resp.status_code == 200 and "Check your email" in resp.content.decode()
    user = User.objects.get(email="new@example.com")
    assert not user.has_usable_password() and user.email_confirmed_at is None
    pref = user.digest
    assert (pref.frequency, pref.jurisdictions, pref.targets) == ("weekly", ["City of Atlanta, GA"], ["new_homes"])
    assert len(mailoutbox) == 1

    link = confirm_link(mailoutbox[0])
    resp = client.get(link[link.index("/free/") :])
    assert resp.status_code == 200 and "You're in" in resp.content.decode()
    user.refresh_from_db()
    assert user.email_confirmed_at is not None
    assert client.get(reverse("account")).status_code == 200  # signed in by the link


def test_free_signup_takes_every_lead_type_by_default(client):
    from permits.leads import TARGETS

    page = client.get(reverse("free_signup")).content.decode()
    assert "Pick as many as you like." in page and "data-select-all" in page and "select-all.js" in page
    signup(client, "all@example.com", targets=tuple(TARGETS))
    assert sorted(DigestPreference.objects.get(user__email="all@example.com").targets) == sorted(TARGETS)


def test_free_signup_limits_targets_and_doesnt_reveal_accounts(client, mailoutbox, settings):
    settings.FREE_MAX_TARGETS = 2  # a cap, when one is set
    resp = signup(client, targets=("new_homes", "demolition", "pools"))
    assert "up to 2 kinds of leads" in resp.content.decode() and not User.objects.exists()

    factories.user("taken@example.com")
    User.objects.filter(email="taken@example.com").update(email_confirmed_at=timezone.now())
    resp = signup(client, "taken@example.com")
    assert "Check your email" in resp.content.decode()  # same answer as a new address
    assert "already have an account" in mailoutbox[-1].body
    assert DigestPreference.objects.filter(user__email="taken@example.com").count() == 1


def test_bad_or_tampered_confirmation_link(client):
    assert client.get(reverse("free_confirm", args=["nope"])).status_code == 400


def test_free_digest_waits_for_confirmation_then_is_weekly_limited_and_without_contact(mailoutbox):
    u = factories.user("free@example.com", active=None, frequency="daily", targets=["new_homes"])
    DigestPreference.objects.filter(pk=u.digest.pk).update(created_at=timezone.now() - timedelta(days=1))
    gc = Contractor.objects.create(state="GA", match_key="ACME", name="Acme Homes", phone="(404) 555-0100")
    factories.permit("NEW-1", record_type="Residential New", contractor=gc)
    factories.permit("HVAC-1", record_type="Residential - HVAC")

    monday = factories.next_monday()  # free digests are weekly, on Mondays
    assert digest.send_due(now=monday)["unconfirmed"] == 1 and not mailoutbox
    User.objects.filter(pk=u.pk).update(email_confirmed_at=timezone.now())
    stats = digest.send_due(now=monday)
    assert stats["sent"] == 1
    body = mailoutbox[0].body
    assert "NEW-1" in body and "HVAC-1" not in body
    assert "Acme Homes" in body and "555-0100" not in body  # names, not phone numbers
    assert "Upgrade to Premium" in body

    # Weekly on the free plan whatever the stored choice: not due again the next day.
    tomorrow = monday + timedelta(days=1)
    Permit.objects.create(jurisdiction="City of Atlanta", record_id="NEW-2", source="x", record_type="Residential New")
    assert digest.send_due(now=tomorrow)["not_due"] == 1


def test_lapsed_subscriber_falls_back_to_the_free_plans_limits():
    u = factories.user(active=False, jurisdictions=["City of Atlanta", "Gwinnett"], targets=["a", "b", "c"])
    from digests.plans import plan_for

    plan = plan_for(u)
    assert not plan.paid and plan.max_areas == 1
    pref = u.digest
    DigestPreference.objects.filter(pk=pref.pk).update(created_at=timezone.now() - timedelta(days=1))
    pref.refresh_from_db()
    factories.permit("G-1", jurisdiction="Gwinnett")
    assert digest.permits_for(pref, timezone.now(), plan) == []  # only the first area


def test_free_preferences_enforce_limits(client):
    u = factories.user(active=None)
    client.force_login(u)
    page = client.get(reverse("digests:preferences")).content.decode()
    assert "free plan" in page and 'name="frequency"' not in page
    resp = client.post(
        reverse("digests:preferences"),
        {"is_enabled": "on", "jurisdictions": ["City of Atlanta, GA", "City of Tampa, FL"], "targets": ["pools"]},
    )
    assert "covers 1 area" in resp.content.decode()
    resp = client.post(
        reverse("digests:preferences"), {"is_enabled": "on", "jurisdictions": ["City of Atlanta, GA"], "targets": []}
    )
    assert "Pick the kind of leads you want." in resp.content.decode()


def test_set_password_for_passwordless_users(client):
    u = User.objects.create_user(email="nopass@example.com")
    client.force_login(u)
    resp = client.post(
        reverse("password_set"), {"new_password1": "a-long-passphrase-9", "new_password2": "a-long-passphrase-9"}
    )
    assert resp.status_code == 302
    u.refresh_from_db()
    assert u.check_password("a-long-passphrase-9")
    assert client.get(reverse("password_set")).status_code == 302  # now it's the change-password page's job


def test_csv_export_is_pro_only_and_covers_my_areas_and_lead_types(client):
    from datetime import date

    pro = factories.user("pro@example.com", active=True, jurisdictions=["City of Atlanta"], targets=["new_homes"])
    gc = Contractor.objects.create(state="GA", match_key="ACME", name="Acme Homes", phone="(404) 555-0100")
    factories.permit("NEW-1", record_type="Residential New", status_date=date.today(), contractor=gc)
    factories.permit("HVAC-1", record_type="Residential - HVAC", status_date=date.today())
    factories.permit("G-1", jurisdiction="Gwinnett", record_type="Residential New", status_date=date.today())
    client.force_login(pro)
    resp = client.get(reverse("digests:export"))
    assert resp.status_code == 200 and resp["Content-Type"] == "text/csv"
    body = b"".join(resp.streaming_content).decode()
    assert body.startswith("targets,jurisdiction,date,record_id")
    assert "NEW-1" in body and "(404) 555-0100" in body
    assert "HVAC-1" not in body and "G-1" not in body

    client.force_login(factories.user("free2@example.com", active=None))
    resp = client.get(reverse("digests:export"))
    assert resp.status_code == 302 and resp.url == reverse("billing:subscribe")
