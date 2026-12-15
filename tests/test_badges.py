from __future__ import annotations

import io
from datetime import date, timedelta

import pytest
from PIL import Image

from records.badges import badge_info, embed_html
from records.contractor_pages import contractor_url
from records.models import Contractor, Permit

pytestmark = pytest.mark.django_db
GW = "Gwinnett County (unincorporated), GA"


def gc(name):
    return Contractor.objects.create(state="GA", match_key=name.upper(), name=name)


def pull(c, n, record_type="Residential New"):
    for i in range(n):
        Permit.objects.create(
            jurisdiction=GW,
            record_id=f"{c.pk}-{record_type}-{i}",
            source="x",
            record_type=record_type,
            status_date=date.today() - timedelta(days=2),
            contractor=c,
        )


def test_top_ten_badge_and_kind_fallback():
    big, mid, small = gc("Big Builder"), gc("Mid Builder"), gc("Small Pools")
    pull(big, 9), pull(mid, 5), pull(small, 2, record_type="Residential Pool")
    for i in range(10):
        pull(gc(f"Filler {i}"), 3, record_type="Residential - HVAC")
    assert badge_info(big) == {
        "eligible": True,
        "area": "Gwinnett County (unincorporated)",
        "rank": 1,
        "what": "Most permits pulled",
        "jurisdiction": GW,
    }
    info = badge_info(small)  # 13th overall, but the only pool builder: not enough of a field for a pool badge
    assert info["eligible"] is False and info["area"] == "Gwinnett County (unincorporated)"


def test_badge_image_page_and_profile_link(client):
    a, b, c = gc("Alpha Homes"), gc("Beta Homes"), gc("Gamma Homes")
    pull(a, 6), pull(b, 4), pull(c, 2)
    resp = client.get(f"/badges/{a.pk}.png")
    assert resp["Content-Type"] == "image/png" and Image.open(io.BytesIO(resp.content)).size == (600, 200)
    profile = client.get(contractor_url(a)).content.decode()
    assert "#1 · Most permits pulled" in profile and "Get the badge for your website" in profile
    page = client.get(contractor_url(a) + "badge/").content.decode()
    assert "#1 in Gwinnett County (unincorporated)" in page and "noindex" in page
    html = embed_html(a, badge_info(a))
    from django.conf import settings

    assert html.startswith(f'<a href="{settings.SITE_URL}{contractor_url(a)}"')
    assert f"/badges/{a.pk}.png" in html


def test_badges_never_break_for_unranked_contractors(client):
    quiet = gc("Quiet Co")
    assert client.get(f"/badges/{quiet.pk}.png").status_code == 200
    assert client.get("/badges/999999.png").status_code == 404
