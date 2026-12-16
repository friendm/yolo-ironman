import io
from datetime import date, timedelta
from decimal import Decimal
from unittest import mock

import pytest
from django.core.management import CommandError, call_command
from django.utils import timezone

from permits.models import Permit as Scraped
from records import ingest
from records.management.commands.ingest_permits import DEFAULT_SOURCES
from records.models import IngestRun, Permit

NOW = timezone.now()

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
    assert [r.source for r in runs] == sorted(DEFAULT_SOURCES)
    assert all(r.created == 1 and r.error == "" for r in runs)
    # An explicit --since wins over every source's minimum lookback.
    assert {r.since for r in runs} == {date(2026, 11, 20)}


def test_the_run_fails_only_when_every_source_fails():
    with (
        mock.patch("records.ingest.fetch", side_effect=RuntimeError("network down")),
        pytest.raises(CommandError, match="2 of 2 sources failed"),
    ):
        call_command("ingest_permits", "--source", "fayette_pdf", "--source", "douglas_pdf", "--since", "2026-12-01")


def test_ingest_command_reports_a_failed_source_and_keeps_going():
    calls = []

    def fake_fetch(source, since, until, limit=None):
        calls.append(source.key)
        if source.key == "atlanta_accela":
            raise RuntimeError("portal down")
        yield scraped("G-1", source=source.key)

    err = io.StringIO()
    with mock.patch("records.ingest.fetch", side_effect=fake_fetch):
        # One broken source doesn't fail the run (it's logged and flagged by check_sources).
        call_command("ingest_permits", "--days", "1", stderr=err)
    assert f"1 of {len(DEFAULT_SOURCES)} sources failed: atlanta_accela" in err.getvalue()
    assert sorted(calls) == sorted(DEFAULT_SOURCES)  # every source ran despite the failure
    assert IngestRun.objects.get(source="atlanta_accela").error == "RuntimeError: portal down"
    assert Permit.objects.filter(record_id="G-1").exists()


def test_every_current_source_runs_by_default():
    assert {"alpharetta_arcgis", "gwinnett_pdf", "nyc_socrata", "philadelphia_arcgis", "tampa_accela"} <= set(
        DEFAULT_SOURCES
    )
    assert "atlanta_arcgis" not in DEFAULT_SOURCES and "cobb_accela" not in DEFAULT_SOURCES


def test_late_posted_sources_look_back_further():
    seen = {}

    def fake_fetch(source, since, until, limit=None):
        seen[source.key] = (since, until)
        return iter(())

    for key in ("gwinnett_pdf", "atlanta_accela"):  # both have run before, so no first-run backfill
        IngestRun.objects.create(source=key, since=date(2026, 11, 1), until=date(2026, 11, 2), finished_at=NOW)
    with mock.patch("records.ingest.fetch", side_effect=fake_fetch):
        call_command(
            "ingest_permits", "--until", "2026-11-30", "--source", "gwinnett_pdf", "--source", "atlanta_accela"
        )
    assert seen["gwinnett_pdf"] == (date(2026, 11, 9), date(2026, 11, 30))  # 21-day minimum
    assert seen["atlanta_accela"] == (date(2026, 11, 27), date(2026, 11, 30))  # default 3 days

    with mock.patch("records.ingest.fetch", side_effect=fake_fetch):
        call_command(
            "ingest_permits", "--since", "2026-11-29", "--until", "2026-11-30", "--source", "gwinnett_pdf", "--force"
        )
    assert seen["gwinnett_pdf"] == (date(2026, 11, 29), date(2026, 11, 30))  # explicit --since wins


def test_export_leads_filters_by_target_and_area(tmp_path):
    import csv

    from records.models import Contractor

    gc = Contractor.objects.create(state="GA", match_key="ACME", name="Acme Builders", phone="(404) 555-0100")
    Permit.objects.create(
        jurisdiction="City of Atlanta, GA",
        record_id="N1",
        source="x",
        record_type="Residential New",
        status_date=date.today(),
        contractor=gc,
    )
    Permit.objects.create(
        jurisdiction="City of Atlanta, GA",
        record_id="H1",
        source="x",
        record_type="Residential - HVAC",
        status_date=date.today(),
    )
    Permit.objects.create(
        jurisdiction="City of Tampa, FL",
        record_id="N2",
        source="x",
        record_type="Residential New",
        status_date=date.today(),
    )
    out = tmp_path / "leads.csv"
    call_command("export_leads", "--target", "new_homes", "--state", "GA", "-o", str(out))
    rows = list(csv.DictReader(out.open()))
    assert [(r["record_id"], r["contractor"], r["contractor_phone"]) for r in rows] == [
        ("N1", "Acme Builders", "(404) 555-0100")
    ]
    assert rows[0]["targets"] == "Job-site services; New homes"
    with pytest.raises(CommandError):
        call_command("export_leads", "--target", "new_homes")


def test_a_source_that_never_ran_backfills_30_days():
    seen = {}

    def fake_fetch(source, since, until, limit=None):
        seen[source.key] = since
        return iter(())

    IngestRun.objects.create(
        source="fayette_pdf", since=date(2026, 11, 1), until=date(2026, 11, 2), error="boom", finished_at=NOW
    )
    with mock.patch("records.ingest.fetch", side_effect=fake_fetch):
        call_command("ingest_permits", "--until", "2026-11-30", "--source", "atlanta_accela", "--source", "fayette_pdf")
        assert seen == {
            "atlanta_accela": date(2026, 10, 31),
            "fayette_pdf": date(2026, 10, 31),
        }  # a failed run doesn't count
        call_command("ingest_permits", "--until", "2026-12-01", "--source", "atlanta_accela")
    assert seen["atlanta_accela"] == date(2026, 11, 28)  # back to the usual 3 days once it has run


def _fetch_counting(calls):
    def fake_fetch(source, since, until, limit=None):
        calls.append((source.key, since, until))
        return iter(())

    return fake_fetch


def test_a_source_fetched_today_is_skipped_on_a_second_run():
    IngestRun.objects.create(source="fayette_pdf", since=date(2026, 11, 1), until=date(2026, 11, 2), finished_at=NOW)
    calls = []
    out = io.StringIO()
    with mock.patch("records.ingest.fetch", side_effect=_fetch_counting(calls)):
        call_command("ingest_permits", "--until", "2026-11-30", "--source", "fayette_pdf")
        call_command("ingest_permits", "--until", "2026-11-30", "--source", "fayette_pdf", stdout=out)
    assert len(calls) == 1
    assert "fayette_pdf: skipped, already fetched 2026-11-09..2026-11-30 today" in out.getvalue()
    assert IngestRun.objects.filter(source="fayette_pdf").count() == 2  # the old run + today's; no skip row

    with mock.patch("records.ingest.fetch", side_effect=_fetch_counting(calls)):
        call_command("ingest_permits", "--until", "2026-11-30", "--source", "fayette_pdf", "--force")
    assert len(calls) == 2


def test_a_wider_range_or_a_failed_run_is_not_skipped():
    calls = []
    with mock.patch("records.ingest.fetch", side_effect=_fetch_counting(calls)):
        call_command("ingest_permits", "--since", "2026-11-28", "--until", "2026-11-30", "--source", "fayette_pdf")
        # A 30-day backfill after a 3-day run still fetches.
        call_command("ingest_permits", "--since", "2026-11-01", "--until", "2026-11-30", "--source", "fayette_pdf")
    assert [c[1] for c in calls] == [date(2026, 11, 28), date(2026, 11, 1)]

    IngestRun.objects.create(
        source="douglas_pdf", since=date(2026, 10, 1), until=date(2026, 11, 30), finished_at=NOW, error="Timeout"
    )
    with mock.patch("records.ingest.fetch", side_effect=_fetch_counting(calls)):
        call_command("ingest_permits", "--since", "2026-11-01", "--until", "2026-11-30", "--source", "douglas_pdf")
    assert calls[-1][0] == "douglas_pdf"  # the earlier run failed, so try again


def test_a_run_from_yesterday_doesnt_count():
    yesterday = NOW - timedelta(days=1)
    IngestRun.objects.create(
        source="fayette_pdf", since=date(2026, 10, 1), until=date(2026, 12, 31), finished_at=yesterday
    )
    calls = []
    with mock.patch("records.ingest.fetch", side_effect=_fetch_counting(calls)):
        call_command("ingest_permits", "--since", "2026-11-01", "--until", "2026-11-30", "--source", "fayette_pdf")
    assert len(calls) == 1
