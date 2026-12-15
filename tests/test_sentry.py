from unittest import mock

from django.core.management import call_command

from records.management.commands import ingest_permits


def test_daily_ingest_checks_in_with_sentry_crons(db):
    with (
        mock.patch.object(ingest_permits, "DEFAULT_SOURCES", []),
        mock.patch("sentry_sdk.monitor") as monitor,
    ):
        call_command("ingest_permits")
    assert monitor.call_args.kwargs["monitor_slug"] == "daily-ingest"


def test_manual_runs_dont_check_in(db):
    with mock.patch("sentry_sdk.monitor") as monitor, mock.patch("records.ingest.run"):
        call_command("ingest_permits", source=["atlanta_accela"])
    monitor.assert_not_called()
