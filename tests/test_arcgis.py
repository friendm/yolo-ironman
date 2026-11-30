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


def test_fallback_attribute_names_and_type_from_prefix():
    from permits.sources import JOHNSCREEK_ARCGIS

    attrs = {
        "JobID": "MECH-26-0767",
        "JobTypeDescription": None,
        "JobStatus": None,
        "JobStatus_original": "Issued",
        "ISSUE_DATE": 1794873600000,
        "JobAddress": "10 Example Rd",
        "OBJECTID": 1,
    }
    permit = arcgis.to_permit(JOHNSCREEK_ARCGIS, attrs)
    assert (permit.record_type, permit.status) == ("Mechanical", "Issued")
    attrs["JobTypeDescription_Original"] = "HVAC Replacement"
    assert arcgis.to_permit(JOHNSCREEK_ARCGIS, attrs).record_type == "HVAC Replacement"


def test_fetch_reads_every_layer_of_a_source():
    from dataclasses import replace

    source = replace(ATLANTA_ARCGIS, extra_layer_urls=("https://example.test/FeatureServer/3",))
    session = FakeSession([page([ATTRS], more=False), page([{**ATTRS, "RecordID": "BB-9"}], more=False)])
    permits = list(arcgis.fetch(source, session=session))  # type: ignore[arg-type]
    assert [p.record_id for p in permits] == ["BB-202600038", "BB-9"]
    assert session.calls[1][1] == "https://example.test/FeatureServer/3/query"


def test_date_only_fields_address_parts_and_row_jurisdiction():
    from permits.sources import SOURCES

    baltimore = SOURCES["baltimore_region_arcgis"]
    p = arcgis.to_permit(baltimore, {"permit_no": "B1", "issue_dt": "2026-09-30", "jurisdiction": "Howard County"})
    assert p.status_date == date(2026, 9, 30) and p.jurisdiction == "Howard County, MD"
    lv = SOURCES["lasvegas_arcgis"]
    p = arcgis.to_permit(lv, {"APNO": "R1", "STNO": 5333, "PREDIR": None, "STNAME": "WHITE COYOTE", "SUFFIX": "PL"})
    assert p.address == "5333 WHITE COYOTE PL"


def test_text_date_layers_filter_by_exact_strings():
    from permits.sources import SOURCES

    sac = SOURCES["sacramento_arcgis"]
    session = FakeSession([page([{"Application": "RES-1", "Status_Date": "10/25/2026", "OBJECTID": 1}], more=False)])
    permits = list(arcgis.fetch(sac, date(2026, 10, 24), date(2026, 10, 25), session=session))  # type: ignore[arg-type]
    assert permits[0].status_date == date(2026, 10, 25)
    assert session.calls[0][2]["params"]["where"] == "Status_Date IN ('10/24/2026', '10/25/2026')"


def test_named_jurisdictions_and_limited_out_fields():
    from permits.sources import SOURCES

    meck = SOURCES["mecklenburg_arcgis"]
    p = arcgis.to_permit(meck, {"permit_number": "R1", "tax_jurisdiction": "CHARLOTTE", "issue_date": 1794873600000})
    assert p.jurisdiction == "City of Charlotte, NC"
    assert arcgis.to_permit(meck, {"permit_number": "R2", "tax_jurisdiction": "WATER"}).jurisdiction == "Water, NC"
    session = FakeSession([page([{"permit_number": "R1", "objectid": 1}], more=False)])
    list(arcgis.fetch(meck, date(2026, 11, 1), date(2026, 11, 2), session=session))  # type: ignore[arg-type]
    out = session.calls[0][2]["params"]["outFields"]
    assert "permit_number" in out and "owner" not in out
