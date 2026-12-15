from __future__ import annotations

from datetime import date, timedelta

import pytest

from records.leaderboard import leaderboard_url, standings
from records.models import Contractor, Permit

pytestmark = pytest.mark.django_db
GW = "Gwinnett County (unincorporated), GA"
TODAY = date(2026, 12, 15)


def gc(name):
    return Contractor.objects.create(state="GA", match_key=name.upper(), name=name)


def pull(c, n, days_ago, record_type="Residential New", area=GW, value=100000):
    for i in range(n):
        Permit.objects.create(
            jurisdiction=area,
            record_id=f"{c.pk}-{days_ago}-{i}",
            source="x",
            record_type=record_type,
            status_date=TODAY - timedelta(days=days_ago),
            contractor=c,
            job_value=value,
        )


def test_ranks_ties_and_movement_against_the_period_before():
    a, b, c, d = gc("Alpha Homes"), gc("Beta Air"), gc("Gamma Pools"), gc("Delta New")
    pull(a, 5, 10)
    pull(b, 3, 10, record_type="Residential - HVAC", value=5000)
    pull(c, 3, 20, record_type="Residential Pool")
    pull(d, 1, 5)
    # the 90 days before: Beta led, Alpha second, Gamma third, Delta absent
    pull(b, 9, 120, record_type="Residential - HVAC")
    pull(a, 4, 120)
    pull(c, 1, 120, record_type="Residential Pool")
    pull(a, 7, 30, area="City of Atlanta, GA")  # another area: not counted
    s = standings(GW, 90, today=TODAY)
    rows = [(r["rank"], r["c"].name, r["n"], r["move"], r["new"]) for r in s["rows"]]
    assert rows == [
        (1, "Alpha Homes", 5, 1, False),
        (2, "Gamma Pools", 3, 1, False),  # ties on 3 broken by value; both rank 2
        (2, "Beta Air", 3, -1, False),
        (4, "Delta New", 1, None, True),
    ]
    assert s["rows"][1]["main"] == "Pools" and (s["contractors"], s["permits"]) == (4, 12)


def test_lead_type_filter():
    a, b = gc("Alpha Homes"), gc("Beta Air")
    pull(a, 2, 3)
    pull(b, 5, 3, record_type="Residential - HVAC")
    names = [r["c"].name for r in standings(GW, 30, kind="new_homes", today=TODAY)["rows"]]
    assert names == ["Alpha Homes"]


def test_pages_filters_and_sitemap(client):
    a = gc("Alpha Homes")
    pull(a, 12, 1, value=250000)
    url = leaderboard_url(GW)
    assert url == "/leaderboards/ga/gwinnett-county-unincorporated/"
    page = client.get(url).content.decode()
    assert "Most permits pulled in Gwinnett County (unincorporated)" in page and "Alpha Homes" in page
    assert "$3,000,000" in page and "noindex" not in page
    filtered = client.get(url + "?period=30&type=pools").content.decode()
    assert "No permits with a named contractor" in filtered and "noindex" in filtered
    assert client.get(url + "?type=nope").status_code == 404
    assert client.get("/leaderboards/ga/nowhere/").status_code == 404
    assert "Gwinnett County (unincorporated)" in client.get("/leaderboards/").content.decode()
    assert url in client.get("/sitemap.xml").content.decode()
    assert url in client.get("/permits/ga/gwinnett-county-unincorporated/").content.decode()
