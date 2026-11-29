from __future__ import annotations

from datetime import date

import pytest

from permits import arcgis
from permits.sources import ATLANTA_ARCGIS

from .conftest import FakeResponse, FakeSession

ATTRS = {
    "RecordID": "BB-202600038",
    "TypeCombo": "Residential Miscellaneous",
    "Status_1": "Routed for Review",
    "Opend": 1767571200000,  # 2026-01-05 00:00 UTC
    "StatusDate": 1767614400000,  # 2026-01-05 12:00 UTC
    "Address": "100 EXAMPLE NE, ATLANTA, GA 30306",
    "Name": "EXAMPLE - MISC. (RES)",
    "JobValue": 75000,
    "PARCEL": "17 00010005049",
    "DisplayX": -84.35674,
    "DisplayY": 33.78252,
    "ACA_Link": "https://aca-prod.accela.com/ATLANTA_GA/Cap/GlobalSearchResults.aspx?QueryText=BB-202600038",
    "ObjectId": 1,
}


def page(features, more):
    payload = {"features": [{"attributes": a} for a in features]}
    if more:
        payload["exceededTransferLimit"] = True
    return FakeResponse(payload=payload)


def test_build_where_is_inclusive_of_until():
    assert arcgis.build_where("Opend", date(2026, 1, 1), date(2026, 1, 31)) == (
        "Opend >= DATE '2026-01-01' AND Opend < DATE '2026-02-01'"
    )
    assert arcgis.build_where("Opend", None, None) == "1=1"


def test_to_permit_maps_fields_and_epoch_dates():
    permit = arcgis.to_permit(ATLANTA_ARCGIS, ATTRS)
    assert permit.record_id == "BB-202600038"
    assert permit.opened_date == date(2026, 1, 5)
    assert permit.status_date == date(2026, 1, 5)
    assert permit.job_value == 75000.0
    assert (permit.latitude, permit.longitude) == (33.78252, -84.35674)
    assert permit.url.endswith("QueryText=BB-202600038")
    assert permit.description is None
    assert permit.raw is ATTRS


def test_fetch_pages_until_the_server_says_there_is_no_more():
    second = {**ATTRS, "RecordID": "BB-2", "ObjectId": 2}
    session = FakeSession([page([ATTRS], more=True), page([second], more=False)])
    permits = list(arcgis.fetch(ATLANTA_ARCGIS, date(2026, 1, 1), date(2026, 1, 31), session=session))  # type: ignore[arg-type]
    assert [p.record_id for p in permits] == ["BB-202600038", "BB-2"]
    offsets = [c[2]["params"]["resultOffset"] for c in session.calls]
    assert offsets == [0, 1]
    assert session.calls[0][2]["params"]["where"].startswith("Opend >= DATE '2026-01-01'")


def test_fetch_respects_limit():
    session = FakeSession([page([ATTRS, {**ATTRS, "RecordID": "BB-2"}], more=True)])
    assert len(list(arcgis.fetch(ATLANTA_ARCGIS, session=session, limit=1))) == 1  # type: ignore[arg-type]


def test_fetch_raises_on_arcgis_error_payload():
    session = FakeSession([FakeResponse(payload={"error": {"code": 400, "message": "Invalid query"}})])
    with pytest.raises(RuntimeError, match="Invalid query"):
        list(arcgis.fetch(ATLANTA_ARCGIS, session=session))  # type: ignore[arg-type]
