from __future__ import annotations

from dataclasses import replace
from datetime import date

from permits import odata
from permits.sources import SOURCES

from .conftest import FakeResponse, FakeSession

ARLINGTON = SOURCES["arlington_odata"]
ROW = {
    "permitNbr": "MECH26-01549",
    "permitTypeCode": "Mechanical",
    "permitStatusCode": "Issued",
    "appliedDate": "2026-11-20T00:00:00.000Z",
    "issuedDate": "2026-11-28T00:00:00.000Z",
    "streetAddressText": "801 15th ST S",
    "permitHolderName": "Example Holder",
    "contractorName": None,
    "permitValueAmt": "1000.0000",
    "latitudeCrd": "38.86105074",
    "longitudeCrd": "-77.06032517",
}


def test_filter_is_inclusive_of_until():
    assert odata.build_filter(ARLINGTON, date(2026, 11, 1), date(2026, 11, 2)) == (
        "issuedDate ge 2026-11-01T00:00:00Z and issuedDate lt 2026-11-03T00:00:00Z"
    )


def test_to_permit_reads_z_suffixed_dates_and_never_names_the_permit_holder():
    p = odata.to_permit(ARLINGTON, ROW)
    assert (p.opened_date, p.status_date) == (date(2026, 11, 20), date(2026, 11, 28))
    assert (p.name, p.job_value, p.latitude) == (None, 1000.0, 38.86105074)  # holders are often homeowners


def test_fetch_pages_with_skip_until_a_short_page():
    source = replace(ARLINGTON, page_size=2)
    session = FakeSession(
        [
            FakeResponse(payload=[ROW, {**ROW, "permitNbr": "B"}]),
            FakeResponse(payload=[{**ROW, "permitNbr": "C"}]),
        ]
    )
    permits = list(odata.fetch(source, date(2026, 11, 1), date(2026, 11, 30), session=session))  # type: ignore[arg-type]
    assert [p.record_id for p in permits] == ["MECH26-01549", "B", "C"]
    assert [c[2]["params"]["$skip"] for c in session.calls] == [0, 2]
    assert session.calls[0][2]["params"]["$orderby"] == "permitNbr"
