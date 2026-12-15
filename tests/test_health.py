import io
from datetime import timedelta
from unittest import mock

import pytest
from django.core import mail
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from records import health
from records.models import IngestRun

pytestmark = pytest.mark.django_db
NOW = timezone.now()


def run(source, days_ago, created, error=""):
    r = IngestRun.objects.create(source=source, since=NOW.date(), until=NOW.date(), created=created, error=error)
    IngestRun.objects.filter(pk=r.pk).update(started_at=NOW - timedelta(days=days_ago))


def steady(source, per_day=5, days=35, skip_last=0):
    for d in range(skip_last, days):
        run(source, d + 0.1, per_day)


def test_healthy_source():
    steady("atlanta_accela")
    h = health.check("atlanta_accela", NOW)
    assert h.ok and h.week == 35 and h.weekly_avg == 35


def test_failing_source():
    steady("atlanta_accela")
    run("atlanta_accela", 0, 0, error="HTTPError: 503\ntraceback")
    h = health.check("atlanta_accela", NOW)
    assert h.status == health.FAILING and "503" in h.detail and "traceback" not in h.detail


def test_silent_source_is_stale():
    steady("atlanta_accela", skip_last=6)
    for d in range(6):
        run("atlanta_accela", d + 0.1, 0)  # runs fine, finds nothing
    assert health.check("atlanta_accela", NOW).status == health.STALE


def test_monthly_source_may_be_quiet_longer():
    assert health.quiet_days_allowed("douglas_pdf") > 30 and health.quiet_days_allowed("atlanta_accela") == 4
    steady("douglas_pdf", skip_last=20)
    for d in range(20):
        run("douglas_pdf", d + 0.1, 0)
    assert health.check("douglas_pdf", NOW).ok


def test_sharp_drop():
    for d in range(7, 35):
        run("dekalb_arcgis", d + 0.1, 40)
    for d in range(7):
        run("dekalb_arcgis", d + 0.1, 1 if d == 0 else 0)
    h = health.check("dekalb_arcgis", NOW)
    assert h.status == health.DROPPED and "1 new permits this week" in h.detail


def test_never_run():
    assert health.check("fayette_pdf", NOW).status == health.NEVER


def test_command_alerts_sentry_and_admins(settings):
    settings.ADMINS = [("Ops", "ops@example.com")]
    steady("atlanta_accela")
    run("gwinnett_accela", 0, 0, error="boom")
    with mock.patch("records.management.commands.check_sources.sentry_sdk.capture_message") as capture:
        call_command("check_sources", stdout=io.StringIO())
    messages = [c.args[0] for c in capture.call_args_list]
    assert messages == ["Source gwinnett_accela is failing: Last run failed: boom"]
    assert len(mail.outbox) == 1 and "gwinnett_accela: failing" in mail.outbox[0].body


@pytest.fixture
def admin_client(client, django_user_model):
    """A staff client past the admin's two-factor check."""
    from django_otp import DEVICE_ID_SESSION_KEY
    from django_otp.plugins.otp_totp.models import TOTPDevice

    user = django_user_model.objects.create_superuser(email="ops@example.com", password="x-long-password-1")
    device = TOTPDevice.objects.create(user=user, name="phone", confirmed=True)
    client.force_login(user)
    session = client.session
    session[DEVICE_ID_SESSION_KEY] = device.persistent_id
    session.save()
    return client


def test_admin_health_page(admin_client):
    run("gwinnett_accela", 0, 0, error="boom")
    resp = admin_client.get(reverse("admin:records_source_health"))
    assert resp.status_code == 200
    body = resp.content.decode()
    assert "FAILING" in body and "gwinnett_accela" in body
    assert "Source health" in admin_client.get(reverse("admin:records_ingestrun_changelist")).content.decode()
