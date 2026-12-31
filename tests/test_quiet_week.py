"""A weekly subscriber with nothing new still gets a short "quiet week" email, so the service doesn't look broken."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from digests import digest
from digests.models import DigestPreference
from sponsors.models import SponsorDay

from . import factories
from .test_sponsors import free_user, sponsor

pytestmark = pytest.mark.django_db


def test_weekly_subscriber_with_nothing_new_gets_a_quiet_week_email(mailoutbox, settings):
    settings.TRADESBIO_URL = "https://tradesbio.com"
    user = free_user(targets=["new_homes"])
    monday = factories.next_monday()
    stats = digest.send_due(now=monday)
    assert stats["quiet"] == 1 and stats["sent"] == 0
    [mail] = mailoutbox
    assert mail.subject.startswith("Quiet week: no new permits in your areas")
    assert "City of Atlanta" in mail.body and "New homes" in mail.body
    assert "your next digest arrives next Monday" in mail.body
    assert reverse("digests:preferences") in mail.body  # the "add lead types or nearby areas" link
    html = mail.alternatives[0][0]
    assert "No new permits matched your digest" in html
    assert "Sponsored · TradesBio" in html  # our own ad, never a paid sponsor's slot
    assert mail.extra_headers["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    pref = DigestPreference.objects.get(user=user)
    assert pref.last_sent_at == monday

    # Not again the same week.
    assert digest.send_due(now=monday + timedelta(hours=2))["not_due"] == 1
    assert len(mailoutbox) == 1


def test_paid_sponsors_are_not_shown_or_counted_in_a_quiet_week(mailoutbox):
    s = sponsor()
    free_user(targets=["new_homes"])
    digest.send_due(now=factories.next_monday())
    assert s.company not in mailoutbox[0].body
    assert not SponsorDay.objects.exists()


def test_a_real_digest_still_wins(mailoutbox):
    free_user(targets=["new_homes"])
    factories.permit("NEW-1", record_type="Residential New")
    stats = digest.send_due(now=factories.next_monday())
    assert stats["sent"] == 1 and stats["quiet"] == 0
    assert "Quiet week" not in mailoutbox[0].subject


def test_no_quiet_email_without_areas_unconfirmed_or_daily(mailoutbox):
    free_user("noarea@example.com", jurisdictions=[])
    unconfirmed = factories.user("new@example.com", active=None)
    DigestPreference.objects.filter(user=unconfirmed).update(created_at=timezone.now() - timedelta(days=1))
    daily = factories.user("daily@example.com", active=True, frequency=DigestPreference.DAILY)
    DigestPreference.objects.filter(user=daily).update(created_at=timezone.now() - timedelta(days=1))
    stats = digest.send_due(now=factories.next_monday())
    assert stats["quiet"] == 0
    assert stats["empty"] == 2 and stats["unconfirmed"] == 1
    assert mailoutbox == []


def test_dry_run_counts_quiet_without_sending(mailoutbox):
    free_user(targets=["new_homes"])
    assert digest.send_due(now=factories.next_monday(), dry_run=True)["quiet"] == 1
    assert mailoutbox == []
    assert DigestPreference.objects.get().last_sent_at is None
