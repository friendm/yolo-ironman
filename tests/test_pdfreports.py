from datetime import date
from unittest import mock

from permits import pdfreports
from permits.sources import GWINNETT_PDF

from .conftest import FakeResponse, FakeSession, fixture_text


def parsed():
    return pdfreports.parse_report(fixture_text("gwinnett_report.txt"))


def test_parse_report_period_and_records():
    start, end, records = parsed()
    assert (start, end) == (date(2026, 11, 16), date(2026, 11, 20))
    assert [r["CASE NUMBER"] for r in records] == ["BLD2026-09001", "COMBLD2025-02616", "RESBLD2026-00077"]
    first = records[0]
    assert first["CONTRACTOR"] == "EXAMPLE BUILDERS, INC."
    assert first["ESTIMATED COST"] == "$13,500.00"
    assert first["ST ADDRESS, CITY"] == "100 SAMPLE PT, LAWRENCEVILLE"
    assert first["COMM/RES"] == "Residential"


def test_wrapped_case_number_and_project_name():
    _, _, records = parsed()
    assert records[1]["CASE NUMBER"] == "COMBLD2025-02616"
    assert records[1]["PROJECT"] == "SAMPLE TENANT"
    assert records[2]["PROJECT"] == "Long Project Name That Wraps To A Second Line"


def test_to_permit_normalizes():
    _, _, records = parsed()
    p = pdfreports.to_permit(GWINNETT_PDF, records[1], "https://example.test/r.pdf")
    assert p.record_id == "COMBLD2025-02616"
    assert p.record_type == "Alterations (Non-Res), Interior Finish"
    assert p.status_date == date(2026, 11, 18) and p.status == "Issued"
    assert p.job_value == 23250.0 and p.parcel == "7125 015"
    assert p.description == "Interior Finish; Use: Industrial Factory; Class: Commercial"
    assert p.raw["CONTRACTOR"] == "SAMPLE ELECTRIC"


def test_report_links_dedupes_and_drops_query():
    html = """
      <a href="/documents/d/gwinnett-county/building-permits-issued-11-16-11-20">Nov 16</a>
      <a href="/documents/d/gwinnett-county/building-permits-issued-11-16-11-20?download=true">Nov 9 (wrong link)</a>
      <a href="/documents/d/gwinnett-county/gc-building-permits-issued-11-2-11-6?amp;download=true">Nov 2</a>
      <a href="/documents/d/gwinnett-county/zoning-map">not a report</a>"""
    links = pdfreports.report_links(GWINNETT_PDF, html)
    assert links == [
        "https://www.gwinnettcounty.com/documents/d/gwinnett-county/building-permits-issued-11-16-11-20",
        "https://www.gwinnettcounty.com/documents/d/gwinnett-county/gc-building-permits-issued-11-2-11-6",
    ]


def report(period, cases):
    lines = [f"PERMITS ISSUED BETWEEN {period}"]
    for case, issued in cases:
        lines += [f"CASE NUMBER {case} PARCEL # 1 ISSUED ON {issued} PROJECT: P", "COMM/RES: Residential"]
    return "\n".join(lines)


def test_fetch_reads_newest_first_and_stops_after_two_older_reports():
    index = "".join(f'<a href="/documents/d/gwinnett-county/permits-issued-{i}">r</a>' for i in range(5))
    texts = [
        report("11/16/2026 AND 11/20/2026", [("BLD-A", "11/17/2026"), ("BLD-B", "11/20/2026")]),
        report("11/09/2026 AND 11/13/2026", [("BLD-C", "11/10/2026")]),
        report("11/02/2026 AND 11/06/2026", [("BLD-D", "11/03/2026")]),
        report("10/26/2026 AND 10/30/2026", [("BLD-E", "10/27/2026")]),
        report("10/19/2026 AND 10/23/2026", [("BLD-F", "10/20/2026")]),
    ]
    session = FakeSession([FakeResponse(index)] + [FakeResponse("pdf") for _ in range(4)])
    with mock.patch.object(pdfreports, "report_text", side_effect=texts):
        permits = list(pdfreports.fetch(GWINNETT_PDF, date(2026, 11, 10), date(2026, 11, 18), session=session))  # type: ignore[arg-type]
    assert [p.record_id for p in permits] == ["BLD-A", "BLD-C"]  # BLD-B is after until; BLD-D.. before since
    assert len(session.calls) == 1 + 4  # index, then reports until two ended before since
