from __future__ import annotations

import re
from datetime import date

import pytest
from django.urls import reverse

from records.models import Contractor, Permit
from records.public import area_url, street_only

pytestmark = pytest.mark.django_db


def make(record_id, record_type, **kw):
    defaults = dict(jurisdiction="City of Atlanta, GA", source="x", status_date=date.today())
    return Permit.objects.create(record_id=record_id, record_type=record_type, **{**defaults, **kw})


def test_street_only_drops_the_house_number():
    assert street_only("1926 DUNHILL DR CHARLOTTE NC 28205") == "DUNHILL DR CHARLOTTE NC 28205"
    assert street_only("12-14 MAIN ST") == "MAIN ST"
    assert street_only("PEACHTREE ST") == "PEACHTREE ST"
    assert street_only("") == ""


def test_area_page_lists_recent_permits_without_house_numbers_or_phones(client):
    gc = Contractor.objects.create(state="GA", match_key="ACME", name="Acme Homes", phone="(404) 555-0100")
    make("N1", "Residential New", address="100 PEACHTREE ST NE", job_value=350000, contractor=gc)
    make("H1", "Residential - HVAC", address="5 ELM ST")
    make("L1", "Business Licenses")  # not a lead: left out
    url = area_url("City of Atlanta, GA")
    assert url == "/permits/ga/city-of-atlanta/"
    page = client.get(url).content.decode()
    assert "Building permits in City of Atlanta, Georgia" in page
    assert "PEACHTREE ST NE" in page and "100 PEACHTREE" not in page
    assert "Acme Homes" in page and "555-0100" not in page
    assert "$350,000" in page and "L1" not in page
    assert "New homes <span>1</span>" in page and "HVAC permits <span>1</span>" in page
    assert "/free/?area=City+of+Atlanta%2C+GA" in page


def test_area_target_page_filters_and_prefills_signup(client):
    make("N1", "Residential New", address="100 PEACHTREE ST NE")
    make("H1", "Residential - HVAC", address="5 ELM ST")
    page = client.get("/permits/ga/city-of-atlanta/new-homes/").content.decode()
    assert "New homes permits in City of Atlanta" in page
    assert "PEACHTREE" in page and "ELM ST" not in page
    assert "target=new_homes" in page
    assert client.get("/permits/ga/city-of-atlanta/not-a-target/").status_code == 404
    assert client.get("/permits/ga/nowhere/").status_code == 404


def test_free_signup_is_prefilled_from_the_page(client):
    page = client.get(reverse("free_signup") + "?area=City+of+Atlanta%2C+GA&target=new_homes").content.decode()
    assert 'value="City of Atlanta, GA" selected' in page
    assert re.search(r'value="new_homes"[^>]*checked', page)


def test_index_sitemap_and_robots(client):
    assert "City of Atlanta" in client.get("/permits/").content.decode()
    xml = client.get("/sitemap.xml").content.decode()
    assert "/permits/ga/city-of-atlanta/</loc>" in xml and "/permits/ga/city-of-atlanta/new-homes/</loc>" in xml
    robots = client.get("/robots.txt").content.decode()
    assert "Sitemap: " in robots and "Disallow: /account/" in robots


def test_lead_type_pages_reuse_the_area_summary(client):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    make("N1", "Residential New", address="100 PEACHTREE ST NE")
    make("H1", "Residential - HVAC", address="5 ELM ST")
    client.get("/permits/ga/city-of-atlanta/")  # builds the area's summary once
    with CaptureQueriesContext(connection) as queries:
        page = client.get("/permits/ga/city-of-atlanta/hvac/").content.decode()
    assert "ELM ST" in page and "PEACHTREE" not in page
    assert not [q for q in queries if "records_permit" in q["sql"]]  # no scan of the permits table


def test_the_summary_never_loads_raw_source_data():
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    from records.public import build_summary

    make("N1", "Residential New", raw={"big": "x" * 10_000})
    with CaptureQueriesContext(connection) as queries:
        summary = build_summary("City of Atlanta, GA")
    assert summary["totals"][""] == 1 and summary["totals"]["new_homes"] == 1
    assert all('"raw"' not in q["sql"] for q in queries)


def test_summary_rows_and_totals_per_type():
    from records.public import SHOWN, build_summary

    for i in range(SHOWN + 5):
        make(f"N{i}", "Residential New", address=f"{i} OAK ST")
    make("H1", "Residential - HVAC")
    summary = build_summary("City of Atlanta, GA")
    assert summary["totals"][""] == SHOWN + 6 and summary["totals"]["new_homes"] == SHOWN + 5
    assert len(summary["rows"][""]) == SHOWN and len(summary["rows"]["new_homes"]) == SHOWN
    assert [r["type"] for r in summary["rows"]["hvac"]] and summary["totals"]["hvac"] == 1
    assert summary["counts"]["new_homes"] == SHOWN + 5 and summary["counts"]["hvac"] == 1


def test_ingest_warms_the_area_pages():
    from unittest import mock

    from django.core.management import call_command

    from records import public

    make("N1", "Residential New")
    with (
        mock.patch("records.ingest.fetch", return_value=iter(())),
        mock.patch.object(public, "build_summary", wraps=public.build_summary) as build,
    ):
        call_command("ingest_permits", "--source", "fayette_pdf", "--since", "2026-12-01")
    built = {c.args[0] for c in build.call_args_list}
    assert "City of Atlanta, GA" in built
    assert public.cache.get(public._summary_key("City of Atlanta, GA"))["totals"][""] == 1
