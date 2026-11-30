from datetime import date
from decimal import Decimal
from unittest import mock

import pytest
from django.core.management import CommandError, call_command

from permits.models import Permit as Scraped
from records import ingest
from records.models import IngestRun, Permit

pytestmark = pytest.mark.django_db


def scraped(record_id="BB-1", source="atlanta_accela", **kw):
    return Scraped(source=source, jurisdiction="City of Atlanta", record_id=record_id, **kw)


def test_merge_creates_then_fills_without_erasing():
    fetched, created = ingest.merge([scraped(description="Restaurant remodel", status="ACA Pending")])
    assert (fetched, created) == (1, 1)
    # The ArcGIS copy of the same record has a job value and coordinates but no description.
    ingest.merge([scraped(source="atlanta_arcgis", job_value=75000.0, latitude=33.7, status="Issued")])
    p = Permit.objects.get()
    assert p.description == "Restaurant remodel"
    assert p.job_value == Decimal("75000.00") and p.latitude == 33.7
    assert p.status == "Issued" and p.source == "atlanta_arcgis"


def test_same_record_number_in_two_jurisdictions_is_two_permits():
    ingest.merge([scraped(), Scraped(source="gwinnett_accela", jurisdiction="Gwinnett", record_id="BB-1")])
    assert Permit.objects.count() == 2


def test_merge_in_batches():
    fetched, created = ingest.merge([scraped(f"BB-{i}") for i in range(5)], batch_size=2)
    assert (fetched, created) == (5, 5)


def test_ingest_command_runs_default_sources_and_records_runs():
    def fake_fetch(source, since, until, limit=None):
        yield scraped(f"{source.key}-1", source=source.key, opened_date=until)

    with mock.patch("records.ingest.fetch", side_effect=fake_fetch):
        call_command("ingest_permits", "--since", "2026-11-20", "--until", "2026-11-22")
    runs = IngestRun.objects.order_by("source")
    assert [(r.source, r.since, r.created, r.error) for r in runs] == [
        ("alpharetta_arcgis", date(2026, 11, 20), 1, ""),
        ("atlanta_accela", date(2026, 11, 20), 1, ""),
        ("dekalb_pdf", date(2026, 11, 20), 1, ""),
        ("gwinnett_accela", date(2026, 11, 20), 1, ""),
        ("gwinnett_pdf", date(2026, 11, 20), 1, ""),  # explicit --since wins over its 21-day lookback
        ("johnscreek_arcgis", date(2026, 11, 20), 1, ""),
    ]


def test_ingest_command_reports_a_failed_source_and_keeps_going():
    calls = []

    def fake_fetch(source, since, until, limit=None):
        calls.append(source.key)
        if source.key == "atlanta_accela":
            raise RuntimeError("portal down")
        yield scraped("G-1", source=source.key)

    with (
        mock.patch("records.ingest.fetch", side_effect=fake_fetch),
        pytest.raises(CommandError, match="atlanta_accela"),
    ):
        call_command("ingest_permits", "--days", "1")
    assert calls == [
        "atlanta_accela",
        "gwinnett_accela",
        "alpharetta_arcgis",
        "johnscreek_arcgis",
        "gwinnett_pdf",
        "dekalb_pdf",
    ]
    assert IngestRun.objects.get(source="atlanta_accela").error == "RuntimeError: portal down"
    assert Permit.objects.filter(record_id="G-1").exists()


def test_new_arcgis_sources_run_by_default():
    from records.management.commands.ingest_permits import DEFAULT_SOURCES

    assert {"alpharetta_arcgis", "johnscreek_arcgis", "gwinnett_pdf", "dekalb_pdf"} <= set(DEFAULT_SOURCES)


def test_late_posted_sources_look_back_further():
    seen = {}

    def fake_fetch(source, since, until, limit=None):
        seen[source.key] = (since, until)
        return iter(())

    with mock.patch("records.ingest.fetch", side_effect=fake_fetch):
        call_command(
            "ingest_permits", "--until", "2026-11-30", "--source", "gwinnett_pdf", "--source", "atlanta_accela"
        )
    assert seen["gwinnett_pdf"] == (date(2026, 11, 9), date(2026, 11, 30))  # 21-day minimum
    assert seen["atlanta_accela"] == (date(2026, 11, 27), date(2026, 11, 30))  # default 3 days

    with mock.patch("records.ingest.fetch", side_effect=fake_fetch):
        call_command("ingest_permits", "--since", "2026-11-29", "--until", "2026-11-30", "--source", "gwinnett_pdf")
    assert seen["gwinnett_pdf"] == (date(2026, 11, 29), date(2026, 11, 30))  # explicit --since wins
