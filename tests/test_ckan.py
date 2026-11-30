from datetime import date

from permits import ckan
from permits.sources import SOURCES

from .conftest import FakeResponse, FakeSession


def test_sql_filters_the_window_on_the_server():
    sql = ckan.sql_for(SOURCES["sanantonio_ckan"], date(2026, 11, 10), date(2026, 11, 26), 1000)
    assert "\"DATE ISSUED\" >= '2026-11-10' AND \"DATE ISSUED\" < '2026-11-27'" in sql
    assert sql.endswith('ORDER BY "_id" LIMIT 1000 OFFSET 1000')


def test_fetch_with_sql_pages_and_maps_fields():
    src = SOURCES["boston_ckan"]
    row = {
        "_id": 1,
        "permitnumber": "A1",
        "permittypedescr": "Short Form",
        "issued_date": "2026-11-17T09:00:00",
        "address": "59 Gove ST",
        "city": "East Boston",
        "declared_valuation": "$7,000.00",
        "_full_text": "x",
    }
    session = FakeSession([FakeResponse(payload={"success": True, "result": {"records": [row]}})])
    permits = list(ckan.fetch(src, date(2026, 11, 10), date(2026, 11, 26), session=session))  # type: ignore[arg-type]
    p = permits[0]
    assert (p.record_id, p.address, p.job_value, p.status_date) == (
        "A1",
        "59 Gove ST East Boston",
        7000.0,
        date(2026, 11, 17),
    )
    assert "_full_text" not in p.raw
    assert session.calls[0][1].endswith("/datastore_search_sql")


def test_text_dates_are_filtered_client_side():
    src = SOURCES["sanjose_ckan"]
    rows = [
        {"_id": 1, "FOLDERNUMBER": "IN", "ISSUEDATE": "11/18/2026 12:00:00 AM"},
        {"_id": 2, "FOLDERNUMBER": "OUT", "ISSUEDATE": "9/1/2026 12:00:00 AM"},
    ]
    session = FakeSession([FakeResponse(payload={"success": True, "result": {"records": rows}})])
    permits = list(ckan.fetch(src, date(2026, 11, 10), date(2026, 11, 26), session=session))  # type: ignore[arg-type]
    assert [p.record_id for p in permits] == ["IN"]
    assert session.calls[0][1].endswith("/datastore_search")


def test_ckan_error_raises():
    import pytest

    session = FakeSession([FakeResponse(payload={"success": False, "error": {"message": "bad sql"}})])
    with pytest.raises(RuntimeError, match="bad sql"):
        list(ckan.fetch(SOURCES["boston_ckan"], date(2026, 11, 1), date(2026, 11, 2), session=session))  # type: ignore[arg-type]


def test_csv_source_downloads_each_year_and_filters_by_date():
    from permits import csvfile

    src = SOURCES["sandiego_csv"]
    body = (
        "APPROVAL_ID,APPROVAL_TYPE,APPROVAL_ISSUE_DATE,GIS_ADDRESS,APPROVAL_VALUATION\n"
        'PMT-1,Building Permit,2026-11-25,"1 Main St, San Diego, CA",125000\n'
        "PMT-2,Building Permit,2026-10-01,2 Main St,\n"
    )
    session = FakeSession([FakeResponse(body)])
    permits = list(csvfile.fetch(src, date(2026, 11, 20), date(2026, 11, 26), session=session))  # type: ignore[arg-type]
    assert [(p.record_id, p.address, p.job_value) for p in permits] == [("PMT-1", "1 Main St, San Diego, CA", 125000.0)]
    assert session.calls[0][1].endswith("approvals_issued_2026_datasd.csv")


def test_csv_without_permit_numbers_gets_a_stable_id():
    from permits import csvfile

    src = SOURCES["stlouis_csv"]
    row = {
        "ADDRESS": "713 LAMI ST",
        "APPLICATIONDATE": "2026-11-18 00:00:00.0",
        "ISSUEDATE": "2026-11-20 00:00:00.0",
        "APPLICATIONDESCRIPTION": "Garage expansion",
        "PROJECTTYPE": "Addition",
        "ESTPROJECTCOST": "50000.0000",
    }
    a, b = csvfile.to_permit(src, row), csvfile.to_permit(src, dict(row))
    assert a.record_id == b.record_id and a.record_id.startswith("STL-")
    assert csvfile.to_permit(src, {**row, "APPLICATIONDESCRIPTION": "Other"}).record_id != a.record_id
    assert (a.status_date, a.job_value) == (date(2026, 11, 20), 50000.0)
