from datetime import date

from permits import socrata
from permits.arcgis import FieldMap
from permits.socrata import SocrataSource
from permits.sources import SOURCES

from .conftest import FakeResponse, FakeSession

SRC = SocrataSource(
    key="t",
    jurisdiction="Test City, TX",
    domain="data.example.gov",
    dataset="abcd-1234",
    date_field="issue_date",
    address_parts=("street_number", "street_name"),
    fields=FieldMap(
        record_id="permit_",
        record_type=("permit_type", "work_type"),
        status_date="issue_date",
        opened_date="application_start_date",
        job_value="reported_cost",
        url="link",
    ),
)
ROW = {
    "permit_": "100123",
    "permit_type": "",
    "work_type": "Renovation",
    "issue_date": "2026-11-25T00:00:00.000",
    "application_start_date": "2026-11-01T00:00:00",
    "street_number": "1460",
    "street_name": "N HOOKER  ST",
    "reported_cost": "$12,500",
    "link": {"url": "https://example.gov/p/100123"},
}


def test_to_permit_maps_fields_dates_parts_and_url_objects():
    p = socrata.to_permit(SRC, ROW)
    assert p.record_id == "100123" and p.record_type == "Renovation"
    assert (p.status_date, p.opened_date) == (date(2026, 11, 25), date(2026, 11, 1))
    assert p.address == "1460 N HOOKER ST" and p.job_value == 12500.0
    assert p.url == "https://example.gov/p/100123"


def test_rows_without_a_record_id_are_skipped():
    assert socrata.to_permit(SRC, {"issue_date": "2026-11-25"}) is None


def test_build_where_for_date_columns_and_text_dates():
    assert socrata.build_where(SRC, date(2026, 11, 20), date(2026, 11, 21)) == (
        "issue_date >= '2026-11-20T00:00:00' AND issue_date < '2026-11-22T00:00:00'"
    )
    dallas = SOURCES["dallas_socrata"]
    assert socrata.build_where(dallas, date(2026, 11, 27), date(2026, 11, 28)) == (
        "issued_date in ('11/27/26', '11/28/26')"
    )
    assert socrata.to_permit(dallas, {"permit_number": "X", "issued_date": "11/28/26"}).status_date == date(
        2026, 11, 28
    )


def test_fetch_pages_until_a_short_page():
    src = SocrataSource(**{**SRC.__dict__, "page_size": 2})
    session = FakeSession(
        [FakeResponse(payload=[ROW, {**ROW, "permit_": "2"}]), FakeResponse(payload=[{**ROW, "permit_": "3"}])]
    )
    permits = list(socrata.fetch(src, date(2026, 11, 20), date(2026, 11, 26), session=session))  # type: ignore[arg-type]
    assert [p.record_id for p in permits] == ["100123", "2", "3"]
    first = session.calls[0][2]["params"]
    assert first["$order"] == ":id" and first["$offset"] == 0 and "issue_date >=" in first["$where"]
    assert session.calls[1][2]["params"]["$offset"] == 2


def test_soda_error_payload_raises():
    import pytest

    session = FakeSession([FakeResponse(payload={"error": True, "message": "bad column"})])
    with pytest.raises(RuntimeError, match="bad column"):
        list(socrata.fetch(SRC, session=session))  # type: ignore[arg-type]


def test_single_kind_datasets_fall_back_to_their_type():
    from permits import socrata
    from permits.sources import SOURCES

    demo = SOURCES["cambridge_demolition_socrata"]
    row = {"id": "140847", "issue_date": "2026-11-20T00:00:00.000", "description": "Demo rear bump out", "dba": "Acme"}
    p = socrata.to_permit(demo, row)
    assert (p.record_type, p.description, p.name, p.jurisdiction) == (
        "Demolition",
        "Demo rear bump out",
        "Acme",
        "City of Cambridge, MA",
    )
    assert socrata.to_permit(demo, {**row, "permit_type": "Demolition: Partial"}).record_type == "Demolition: Partial"


def test_contractor_from_typed_contacts_prefers_the_general_contractor():
    from permits import socrata
    from permits.sources import SOURCES

    chicago = SOURCES["chicago_socrata"]
    row = {
        "permit_": "100",
        "contact_1_type": "OWNER",
        "contact_1_name": "SOMEONE",
        "contact_2_type": "MASON CONTRACTOR",
        "contact_2_name": "MARK C. CONSTRUCTION CORP",
        "contact_3_type": "CONTRACTOR-GENERAL CONTRACTOR",
        "contact_3_name": "BIG GC LLC",
    }
    assert socrata._contractor(chicago, row) == "BIG GC LLC"
    del row["contact_3_name"]
    assert socrata._contractor(chicago, row) == "MARK C. CONSTRUCTION CORP"
    assert socrata._contractor(chicago, {"contact_1_type": "OWNER", "contact_1_name": "X"}) is None


def test_contractor_lists_keep_the_first_name():
    from permits import socrata
    from permits.sources import SOURCES

    nola = SOURCES["neworleans_socrata"]
    assert (
        socrata._contractor(nola, {"contractors": "Hive Service Group, Little Shepherd Elec"}) == "Hive Service Group"
    )
