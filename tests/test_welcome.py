from datetime import timedelta

import pytest
from django.utils import timezone

from accounts.models import User
from digests import digest
from records.models import Permit

from . import factories
from .test_free_plan import confirm_link, signup

pytestmark = pytest.mark.django_db


def seen(record_id, days_ago, **kw):
    p = factories.permit(record_id, jurisdiction="City of Atlanta, GA", **{"record_type": "Residential New", **kw})
    Permit.objects.filter(pk=p.pk).update(first_seen_at=timezone.now() - timedelta(days=days_ago))


def test_confirming_sends_last_weeks_permits_once(client, mailoutbox):
    seen("WEEK-1", 2)
    seen("OLD-1", 12)  # older than a week, so left out while there's something newer
    seen("POOL-1", 1, record_type="Residential Swimming Pool")  # not a chosen lead type
    signup(client)
    link = confirm_link(mailoutbox[0])
    resp = client.get(link[link.index("/free/") :])
    assert "emailed you the past week's permits" in resp.content.decode()
    assert len(mailoutbox) == 2
    welcome = mailoutbox[1]
    assert welcome.subject.startswith("Welcome: 1 permit from the past week")
    assert "WEEK-1" in welcome.body and "OLD-1" not in welcome.body and "POOL-1" not in welcome.body
    assert "Your regular digest arrives Monday" in welcome.body
    html = welcome.alternatives[0][0]
    assert "Welcome to" in html and "WEEK-1" in html
    # The digest schedule is untouched, and a second click doesn't send it again.
    assert User.objects.get(email="new@example.com").digest.last_sent_at is None
    client.get(link[link.index("/free/") :])
    assert len(mailoutbox) == 2


def test_a_quiet_week_falls_back_to_the_past_month(client, mailoutbox):
    seen("MONTH-1", 20)
    seen("ANCIENT-1", 45)
    signup(client)
    link = confirm_link(mailoutbox[0])
    resp = client.get(link[link.index("/free/") :])
    assert "emailed you the past month's permits" in resp.content.decode()
    welcome = mailoutbox[1]
    assert welcome.subject.startswith("Welcome: 1 permit from the past month")
    assert "MONTH-1" in welcome.body and "ANCIENT-1" not in welcome.body


def test_no_welcome_when_nothing_matches(client, mailoutbox):
    signup(client)
    link = confirm_link(mailoutbox[0])
    resp = client.get(link[link.index("/free/") :])
    assert len(mailoutbox) == 1 and "emailed you the past week" not in resp.content.decode()


def test_unconfirmed_users_get_no_welcome(mailoutbox):
    u = factories.user("x@example.com", active=None, jurisdictions=["City of Atlanta, GA"])
    seen("WEEK-1", 1)
    assert not digest.send_welcome(u) and not mailoutbox


def test_a_failed_send_doesnt_break_confirmation(client, mailoutbox, monkeypatch):
    seen("WEEK-1", 1)
    signup(client)
    link = confirm_link(mailoutbox[0])

    def boom(*a, **kw):
        raise RuntimeError("smtp down")

    monkeypatch.setattr("django.core.mail.EmailMultiAlternatives.send", boom)
    resp = client.get(link[link.index("/free/") :])
    assert resp.status_code == 200 and "You're in" in resp.content.decode()
