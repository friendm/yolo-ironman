"""Untrusted text from permit sources and forms can't become script, a formula or an off-site redirect."""

import pytest
from django.urls import reverse

from records import ingest
from records.exports import rows, safe_cell
from records.models import Permit
from tests import factories
from tests.test_records import scraped

pytestmark = pytest.mark.django_db


def test_ingest_drops_non_http_urls():
    ingest.merge([scraped("BB-1", url="javascript:alert(1)"), scraped("BB-2", url="https://example.gov/r/2")])
    assert Permit.objects.get(record_id="BB-1").url == ""
    assert Permit.objects.get(record_id="BB-2").url == "https://example.gov/r/2"


def test_link_is_blank_for_a_stored_script_url():
    assert Permit(url="JavaScript:alert(1)").link == ""
    assert Permit(url="data:text/html,x").link == ""
    assert Permit(url="https://example.gov").link == "https://example.gov"


def test_csv_cells_that_look_like_formulas_stay_text():
    assert safe_cell('=HYPERLINK("http://evil","x")') == '\'=HYPERLINK("http://evil","x")'
    assert safe_cell("+1 555") == "'+1 555" and safe_cell("@SUM(A1)") == "'@SUM(A1)"
    assert safe_cell("ACME LLC") == "ACME LLC" and safe_cell(12) == 12
    ingest.merge([scraped("BB-3", description="=cmd|' /C calc'!A0")])
    (row,) = rows(Permit.objects.filter(record_id="BB-3"))
    assert row[-2].startswith("'=")


def test_follow_never_redirects_off_site(client):
    from tests.test_contractor_pages import gc

    u = factories.user("f@example.com", active=None)
    client.force_login(u)
    c = gc()
    url = reverse("contractors:follow", args=[c.pk])
    assert client.post(url, {"next": "https://evil.example/phish"})["Location"] != "https://evil.example/phish"
    assert client.post(url, {"next": "//evil.example"})["Location"] != "//evil.example"
    assert client.post(url, {"next": "/atlanta/"})["Location"] == "/atlanta/"
