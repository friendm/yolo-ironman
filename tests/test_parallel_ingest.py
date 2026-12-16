import io
import threading
import time
from datetime import date
from types import SimpleNamespace
from unittest import mock

import pytest
from django.core.management import call_command
from django.db import OperationalError

from permits.models import Permit as Scraped
from permits.sources import SOURCES, host_of
from records import ingest
from records.management.commands import ingest_permits
from records.management.commands.ingest_permits import DEFAULT_SOURCES, group_sources
from records.models import Permit

pytestmark = pytest.mark.django_db


def test_host_of_each_kind_of_source():
    assert host_of(SOURCES["dekalb_arcgis"]) == "dcgis.dekalbcountyga.gov"  # ArcGIS layer URL
    assert host_of(SOURCES["atlanta_accela"]) == "aca-prod.accela.com"  # Accela host
    assert host_of(SOURCES["fayette_pdf"]) == "fayettecountyga.gov"  # PDF index page


def test_sources_on_one_website_or_jurisdiction_share_a_group():
    groups = group_sources(DEFAULT_SOURCES)
    assert sorted(k for g in groups for k in g) == sorted(DEFAULT_SOURCES)  # each source exactly once
    group_of = {key: i for i, g in enumerate(groups) for key in g}
    for i, group in enumerate(groups):
        for key in DEFAULT_SOURCES:
            if host_of(SOURCES[key]) in {host_of(SOURCES[k]) for k in group}:
                assert group_of[key] == i, f"{key} shares a website with group {group}"
    # Two DeKalb sources on different websites still never write the same county's rows at once.
    assert group_of["dekalb_arcgis"] == group_of["dekalb_pdf"]
    # Unrelated sites run separately: plenty of groups to spread across workers.
    assert group_of["fayette_pdf"] != group_of["douglas_pdf"]
    assert len(groups) > 30


def test_groups_keep_order_and_put_the_longest_first():
    groups = group_sources(DEFAULT_SOURCES)
    assert [len(g) for g in groups] == sorted((len(g) for g in groups), reverse=True)
    for group in groups:
        assert group == sorted(group, key=DEFAULT_SOURCES.index)


def test_parallel_run_never_hits_one_website_twice_at_once(monkeypatch):
    keys = ["fayette_pdf", "douglas_pdf", "dekalb_arcgis", "dekalb_pdf", "atlanta_accela", "gwinnett_accela"]
    busy: dict[str, int] = {}
    seen = {"most": 0, "overlap": 0}
    lock = threading.Lock()

    def fake_run(key, since, until):
        host = host_of(SOURCES[key])
        with lock:
            busy[host] = busy.get(host, 0) + 1
            seen["overlap"] = max(seen["overlap"], busy[host])
            seen["most"] = max(seen["most"], sum(busy.values()))
        time.sleep(0.05)
        with lock:
            busy[host] -= 1
        return SimpleNamespace(fetched=1, created=1)

    monkeypatch.setattr(ingest_permits, "connection", SimpleNamespace(vendor="postgresql", in_atomic_block=False))
    monkeypatch.setattr(ingest_permits.connections, "close_all", lambda: None)
    no_runs_yet = mock.Mock(
        **{
            "filter.return_value.exists.return_value": True,
            "filter.return_value.order_by.return_value.first.return_value": None,
        }
    )
    with (
        mock.patch.object(ingest, "run", side_effect=fake_run),
        mock.patch.object(ingest_permits.IngestRun, "objects", no_runs_yet),
    ):
        call_command("ingest_permits", *[a for k in keys for a in ("--source", k)], "--since", "2026-12-01")
    assert seen["overlap"] == 1  # one request stream per website
    assert seen["most"] > 1  # but several websites at once


def test_a_failing_source_doesnt_stop_the_others_in_parallel(monkeypatch):
    def fake_run(key, since, until):
        if key == "fayette_pdf":
            raise RuntimeError("site down")
        return SimpleNamespace(fetched=2, created=1)

    monkeypatch.setattr(ingest_permits, "connection", SimpleNamespace(vendor="postgresql", in_atomic_block=False))
    monkeypatch.setattr(ingest_permits.connections, "close_all", lambda: None)
    calls = []
    err = io.StringIO()
    with mock.patch.object(ingest, "run", side_effect=lambda *a: calls.append(a[0]) or fake_run(*a)):
        call_command(
            "ingest_permits", "--source", "fayette_pdf", "--source", "douglas_pdf", "--since", "2026-12-01", stderr=err
        )
    assert sorted(calls) == ["douglas_pdf", "fayette_pdf"]
    assert "1 of 2 sources failed: fayette_pdf" in err.getvalue()


def test_inside_a_transaction_or_on_sqlite_sources_run_one_at_a_time():
    # SQLite takes one writer at a time, and threads couldn't see the test's open transaction.
    threads = set()
    with mock.patch.object(
        ingest, "run", side_effect=lambda *a: threads.add(threading.current_thread().name) or mock.Mock()
    ):
        call_command("ingest_permits", "--source", "fayette_pdf", "--source", "douglas_pdf", "--since", "2026-12-01")
    assert threads == {threading.current_thread().name}


def scraped(record_id, contractor="Acme Builders LLC"):
    return Scraped(
        source="fayette_pdf",
        jurisdiction="Fayette County, GA",
        record_id=record_id,
        contractor=contractor,
        opened_date=date(2026, 12, 1),
    )


def test_a_deadlocked_batch_is_written_again():
    real = ingest._save_contractors
    calls = {"n": 0}

    def deadlock_once(updates):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OperationalError("deadlock detected")
        return real(updates)

    with (
        mock.patch.object(ingest, "_save_contractors", side_effect=deadlock_once),
        mock.patch.object(ingest.time, "sleep"),
    ):
        assert ingest.merge([scraped("F-1"), scraped("F-2")]) == (2, 2)
    assert Permit.objects.count() == 2
    assert Permit.objects.filter(contractor__name__icontains="Acme").count() == 2
    assert Permit.objects.first().contractor.permit_count == 2


def test_other_database_errors_are_not_retried():
    with (
        mock.patch.object(ingest, "_save_contractors", side_effect=OperationalError("disk full")),
        pytest.raises(OperationalError, match="disk full"),
    ):
        ingest.merge([scraped("F-1")])
    assert not Permit.objects.exists()
