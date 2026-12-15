from __future__ import annotations

import io
from datetime import date

import pytest
from django.utils import timezone

from records.models import Contractor, Permit
from records.reports import report_url, stats

pytestmark = pytest.mark.django_db
ATL = "City of Atlanta, GA"


def make(rid, day, record_type="Residential New", **kw):
    return Permit.objects.create(
        jurisdiction=ATL, record_id=rid, source="x", record_type=record_type, status_date=day, **kw
    )


def last_month():
    first = timezone.localdate().replace(day=1)
    prev_end = first.replace(day=1).toordinal() - 1
    d = date.fromordinal(prev_end)
    return d.year, d.month


def test_stats_compare_with_the_month_before_and_rank_contractors():
    gc = Contractor.objects.create(state="GA", match_key="SR", name="Summit Ridge Homes")
    make("N1", date(2026, 11, 3), contractor=gc, job_value=400000, address="100 MAPLE CT")
    make("N2", date(2026, 11, 9), contractor=gc, job_value=300000)
    make("H1", date(2026, 11, 10), record_type="Residential - HVAC")
    make("L1", date(2026, 11, 11), record_type="Business Licenses")  # not a permit: excluded
    make("O1", date(2026, 10, 2))
    s = stats(ATL, 2026, 11)
    assert (s["total"], s["prev_total"], s["total_change"]) == (3, 1, 200)
    assert s["top"][0]["c"] == gc and s["top"][0]["n"] == 2
    assert s["biggest"][0]["street"] == "MAPLE CT"
    homes = next(k for k in s["kinds"] if k["label"] == "New homes")
    assert (homes["n"], homes["change"]) == (2, 100)


def test_report_page_has_share_tags_and_png_card(client):
    y, m = last_month()
    make("N1", date(y, m, 5), job_value=250000)
    url = report_url(ATL, y, m)
    page = client.get(url).content.decode()
    assert "building permits," in page and 'property="og:image"' in page and "card.png" in page
    resp = client.get(report_url(ATL, y, m, card=True))
    assert resp["Content-Type"] == "image/png"
    from PIL import Image

    img = Image.open(io.BytesIO(b"".join([resp.content])))
    assert img.size == (1200, 630)


def test_missing_months_and_areas_are_404(client):
    assert client.get("/reports/ga/city-of-atlanta/2026-13/").status_code == 404
    assert client.get("/reports/ga/nowhere/2026-01/").status_code == 404
    assert client.get("/reports/ga/city-of-atlanta/2099-01/").status_code == 404
    assert client.get("/reports/ga/city-of-atlanta/2020-01/").status_code == 404  # no permits that month


def test_index_area_list_and_sitemap(client):
    y, m = last_month()
    for i in range(10):
        make(f"N{i}", date(y, m, 1 + i))
    assert ATL in client.get("/reports/").content.decode()
    assert report_url(ATL, y, m) in client.get("/reports/ga/city-of-atlanta/").content.decode()
    assert report_url(ATL, y, m) in client.get("/sitemap.xml").content.decode()
