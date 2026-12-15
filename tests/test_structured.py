from __future__ import annotations

import json
import re
from datetime import date

import pytest

from records.contractor_pages import contractor_url
from records.leaderboard import leaderboard_url
from records.models import Contractor, Permit
from records.reports import report_url
from records.structured import to_jsonld

pytestmark = pytest.mark.django_db
GW = "Gwinnett County (unincorporated), GA"


def graph(page: str) -> list[dict]:
    blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)
    assert blocks, "no JSON-LD on the page"
    return [node for b in blocks for node in json.loads(b)["@graph"]]


def types(nodes):
    return {n["@type"] for n in nodes}


def test_embedding_is_safe():
    text = to_jsonld({"@type": "Thing", "name": "</script><b>x</b> & co"})
    assert "</script>" not in text and json.loads(text)["@graph"][0]["name"] == "</script><b>x</b> & co"


def test_public_pages_describe_themselves(client):
    c = Contractor.objects.create(state="GA", match_key="ALPHA", name="ALPHA HOMES", license_number="GEN CONT X1")
    for i in range(3):
        Permit.objects.create(
            jurisdiction=GW,
            record_id=f"N{i}",
            source="x",
            record_type="Residential New",
            status_date=date.today().replace(day=1),
            contractor=c,
        )
    nodes = graph(client.get(contractor_url(c)).content.decode())
    org = next(n for n in nodes if n["@type"] == "Organization")
    assert org["name"] == "Alpha Homes" and org["identifier"] == "GEN CONT X1"
    assert org["areaServed"][0]["name"] == GW and "BreadcrumbList" in types(nodes)

    board = graph(client.get(leaderboard_url(GW)).content.decode())
    items = next(n for n in board if n["@type"] == "ItemList")
    assert items["itemListElement"][0]["position"] == 1 and items["itemListElement"][0]["url"].endswith(
        contractor_url(c)
    )

    today = date.today()
    report = graph(client.get(report_url(GW, today.year, today.month)).content.decode())
    ds = next(n for n in report if n["@type"] == "Dataset")
    assert ds["temporalCoverage"].startswith(f"{today:%Y-%m}-01/") and ds["image"].endswith("card.png")

    assert "BreadcrumbList" in types(graph(client.get("/permits/ga/gwinnett-county-unincorporated/").content.decode()))
    assert {"WebSite", "Organization"} <= types(graph(client.get("/").content.decode()))
