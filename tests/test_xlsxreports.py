from __future__ import annotations

import io
from datetime import date, datetime

import openpyxl

from permits import xlsxreports
from permits.sources import SOURCES

from .conftest import FakeResponse, FakeSession

HOUSTON = SOURCES["houston_xlsx"]
BASE = "https://www.houstonpermittingcenter.org/sites/g/files/nwywnm431/files"


def workbook(rows) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in [
        ("Web eReport",),
        ("From: 2026/11/16 ",),
        (),
        ("Zip Code", "Permit Date", "Permit Type", "Project No", "Address", "Comments"),
        *rows,
        ("* Information provided to City by applicant",),
    ]:
        ws.append(list(r))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


VIEWER = (
    "https://view.officeapps.live.com/op/view.aspx?src=https%3A%2F%2Fwww.houstonpermittingcenter.org"
    "%2Fsites%2Fg%2Ffiles%2Fnwywnm431%2Ffiles%2F2026-11%2FNov%252016-22.xlsx&amp;wdOrigin=BROWSELINK"
)
INDEX = f'''<a href="{VIEWER}">Nov 16-22</a> <a href="{BASE}/2026-02/jan19_25.xlsx">Jan 19-25</a>'''


def test_links_unwrap_the_office_viewer_and_keep_upload_month():
    links = xlsxreports.report_links(HOUSTON, INDEX)
    assert links == [f"{BASE}/2026-11/Nov%2016-22.xlsx", f"{BASE}/2026-02/jan19_25.xlsx"]
    assert xlsxreports.upload_month(links[0]) == date(2026, 11, 1)


def test_fetch_reads_rows_by_date_and_skips_old_folders():
    content = workbook(
        [
            (77002, datetime(2026, 11, 16), "Building Pmt", 26088931, "600 TRAVIS ST 4600", "FLOOR REMODEL"),
            ("77006", "2026/11/14", "Demolition", "26000001", "1 EXAMPLE ST", "DEMO"),  # older text-date layout
        ]
    )
    session = FakeSession([FakeResponse(text=INDEX), FakeResponse(content=content)])
    permits = list(xlsxreports.fetch(HOUSTON, date(2026, 11, 15), date(2026, 11, 22), session=session))  # type: ignore[arg-type]
    assert len(session.calls) == 2  # the February file is never downloaded
    [p] = permits
    assert (p.record_id, p.record_type, p.status_date) == ("26088931", "Building Pmt", date(2026, 11, 16))
    assert p.address == "600 TRAVIS ST 4600, HOUSTON, TX 77002"
    assert p.description == "FLOOR REMODEL"
