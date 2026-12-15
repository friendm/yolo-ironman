from __future__ import annotations

from datetime import date, timedelta

import pytest

from records.contractor_pages import contractor_url
from records.leaderboard import leaderboard_url
from records.models import Contractor, Permit

pytestmark = pytest.mark.django_db
GW = "Gwinnett County (unincorporated), GA"


def builder(name, n, last=None):
    c = Contractor.objects.create(state="GA", match_key=name.upper(), name=name, last_permit_date=last)
    for i in range(n):
        Permit.objects.create(
            jurisdiction=GW,
            record_id=f"{name}-{i}",
            source="x",
            record_type="Residential New",
            status_date=date.today() - timedelta(days=3),
            contractor=c,
            address=f"{i} OAK ST, SNELLVILLE",
        )
    return c


def test_contractor_title_similar_contractors_and_updated(client):
    a = builder("ALPHA HOMES", 4, last=date(2026, 12, 12))
    builder("BETA HOMES", 3), builder("GAMMA HOMES", 2)
    page = client.get(contractor_url(a)).content.decode()
    assert "<title>Alpha Homes: building permits and recent jobs in Gwinnett County (unincorporated)" in page
    assert "<h1>Alpha Homes</h1>" in page
    assert "Similar contractors in Gwinnett County (unincorporated)" in page and "Beta Homes" in page
    assert "Latest permit December 12, 2026" in page


def test_leaderboard_lists_other_areas_in_the_state(client):
    builder("ALPHA HOMES", 3)
    page = client.get(leaderboard_url(GW)).content.decode()
    assert "Other areas in Georgia" in page and leaderboard_url("City of Atlanta, GA") in page
    assert "Updated " in page and "most building permits, last 90 days" in page


def test_sitemap_has_lastmod(client):
    a = builder("ALPHA HOMES", 10, last=date(2026, 12, 12))  # busy enough for a leaderboard entry
    xml = client.get("/sitemap.xml").content.decode()
    assert "<loc>http" in xml and f"{contractor_url(a)}</loc><lastmod>2026-12-12</lastmod>" in xml
    assert f"{leaderboard_url(GW)}</loc><lastmod>{date.today().isoformat()}</lastmod>" in xml
