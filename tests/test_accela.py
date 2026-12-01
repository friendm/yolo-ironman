from __future__ import annotations

from datetime import date

import pytest
from bs4 import BeautifulSoup

from permits import accela
from permits.accela import AccelaClient, AccelaError, AccelaSource, LoginRequired

from .conftest import FakeSession, fixture_text

SOURCE = AccelaSource(key="test_accela", jurisdiction="Test City", agency="ATLANTA_GA")


def soup(name: str) -> BeautifulSoup:
    return BeautifulSoup(fixture_text(name), "lxml")


def test_form_fields_skips_buttons_and_unchecked_boxes():
    data = accela.form_fields(soup("accela_search.html"))
    assert data["__VIEWSTATE"] == "VS-SEARCH"
    assert data["ctl00$PlaceHolderMain$ddlSearchType"] == "0"
    assert data["ctl00$PlaceHolderMain$generalSearchForm$ddlGSPermitType"] == ""
    assert "ctl00$PlaceHolderMain$chkCrossModuleSearch" not in data


def test_parse_results_reads_rows_links_and_next_page():
    page = accela.parse_results(soup("accela_results_page1.html"), SOURCE.search_url)
    assert [r["Record Number"] for r in page.rows] == ["BB-202699001", "BB-202699002"]
    assert page.rows[0]["Address"] == "100 EXAMPLE ST NE, ATLANTA GA 30303"
    assert page.links[0].startswith("https://aca-prod.accela.com/ATLANTA_GA/Cap/CapDetail.aspx?")
    assert "capID3=00AAA" in page.links[0]
    assert page.total_text == "Showing 1-2 of 3"
    assert page.next_target == "ctl00$PlaceHolderMain$dgvPermitList$gdvPermitList$ctl13$ctl14"


def test_parse_results_last_page_has_no_next():
    page = accela.parse_results(soup("accela_results_page2.html"), SOURCE.search_url)
    assert len(page.rows) == 1
    assert page.next_target is None


def test_to_permit_normalizes_a_row():
    page = accela.parse_results(soup("accela_results_page1.html"), SOURCE.search_url)
    permit = accela.to_permit(SOURCE, page.rows[0], page.links[0])
    assert permit.record_id == "BB-202699001"
    assert permit.record_type == "Commercial Alteration"
    assert permit.opened_date == date(2026, 11, 25)
    assert permit.status == "ACA Pending"
    assert permit.name == "Example Suite 200"
    assert permit.description == "Interior renovation of suite 200"


def test_to_permit_reads_gwinnett_column_names():
    row = {
        "Date": "11/25/2026",
        "Permit Number": "COMBLD2026-00001",
        "Permit Type": "Building",
        "Project Name": "Example Church",
        "Status": "Issued",
    }
    permit = accela.to_permit(SOURCE, row, None)
    assert (permit.record_id, permit.record_type, permit.name) == (
        "COMBLD2026-00001",
        "Building",
        "Example Church",
    )


def test_search_posts_dates_with_csrf_headers_and_follows_next(html):
    session = FakeSession(
        [
            html("accela_search.html"),
            html("accela_results_page1.html"),
            html("accela_results_page2.html"),
        ]
    )
    client = AccelaClient(SOURCE, session)  # type: ignore[arg-type]
    permits = list(client.search(accela.date_fields(date(2026, 11, 25), date(2026, 11, 25))))

    assert [p.record_id for p in permits] == [
        "BB-202699001",
        "BB-202699002",
        "BB-202699003",
    ]
    (_, _, first), (_, _, search), (_, _, nxt) = session.calls
    assert search["data"]["__EVENTTARGET"] == accela.SEARCH_BUTTON
    assert search["data"][accela.FORM + "txtGSStartDate"] == "11/25/2026"
    assert search["data"]["__VIEWSTATE"] == "VS-SEARCH"
    assert search["headers"] == {
        "Referer": SOURCE.search_url,
        "Origin": "https://aca-prod.accela.com",
    }
    # The next-page postback carries the results page's own view state.
    assert nxt["data"]["__EVENTTARGET"].endswith("$ctl14")
    assert nxt["data"]["__VIEWSTATE"] == "VS-PAGE1"


def test_login_page_raises_login_required(html):
    client = AccelaClient(SOURCE, FakeSession([html("accela_login.html")]))  # type: ignore[arg-type]
    with pytest.raises(LoginRequired):
        list(client.search({}))


def test_error_message_without_results_raises(html):
    session = FakeSession([html("accela_search.html"), html("accela_csrf_error.html")])
    client = AccelaClient(SOURCE, session)  # type: ignore[arg-type]
    with pytest.raises(AccelaError, match="cross-site request forgery"):
        list(client.search({}))


def test_fetch_searches_one_day_at_a_time_and_dedupes(html):
    session = FakeSession(
        [
            html("accela_search.html"),
            html("accela_results_page2.html"),  # 11/24
            html("accela_search.html"),
            html("accela_results_page2.html"),  # 11/25 repeats the same record
        ]
    )
    permits = list(accela.fetch(SOURCE, date(2026, 11, 24), date(2026, 11, 25), session=session))  # type: ignore[arg-type]
    assert [p.record_id for p in permits] == ["BB-202699003"]
    days = [c[2]["data"][accela.FORM + "txtGSStartDate"] for c in session.calls if c[0] == "POST"]
    assert days == ["11/24/2026", "11/25/2026"]


def test_fetch_by_type_stops_once_a_page_is_older_than_since(html):
    source = AccelaSource(
        key="t",
        jurisdiction="T",
        agency="GWINNETT",
        supports_date_range=False,
        permit_types=("Building/Commercial/NA/NA",),
    )
    # Page 1 is dated 11/25 and links to page 2 (dated 11/24). With since=11/25 the 11/24 page is
    # out of range, so nothing from it is kept and no third request is made.
    session = FakeSession(
        [
            html("accela_search.html"),
            html("accela_results_page1.html"),
            html("accela_results_page2.html"),
        ]
    )
    permits = list(accela.fetch(source, date(2026, 11, 25), date(2026, 11, 30), session=session))  # type: ignore[arg-type]
    assert [p.record_id for p in permits] == ["BB-202699001", "BB-202699002"]
    search = session.calls[1][2]["data"]
    assert search[accela.FORM + "ddlGSPermitType"] == "Building/Commercial/NA/NA"
    assert not session.responses


def test_fetch_by_type_requires_permit_types():
    source = AccelaSource(key="t", jurisdiction="T", agency="GWINNETT", supports_date_range=False)
    with pytest.raises(AccelaError, match="permit_types"):
        list(accela.fetch(source, date(2026, 11, 1), date(2026, 11, 2), session=FakeSession([])))  # type: ignore[arg-type]


DETAIL = """<html><body>
<h1><span>Licensed Professional:</span></h1><span><table role='presentation' id='tbl_licensedps'><tr><td></td><td>
DWIGHT E WINKLEY <br/> EXAMPLE CONSTRUCTION INC.<br/> 2011-01<br/> 222 CHURCH ROAD<br/> MORELAND, GA, 30259<br/>
<table><tr><td>Home Phone:</td><td><div class="ACA_PhoneNumberLTR">7702529056</div></td></tr></table>
<table><tr><td>Fax:</td><td><div class="ACA_PhoneNumberLTR">6784230567</div></td></tr></table>GEN CONT  RLCO001267<br/>
</td></tr></table></span>
<div>Work Location</div><div>
 2125 MARSHALLS
*</div>
<div>Cost of Construction
($)
:
$47,000.00</div></body></html>"""


def test_detail_page_gives_contractor_phone_license_and_cost():
    d = accela.parse_detail(DETAIL)
    assert d == {
        "contractor": "EXAMPLE CONSTRUCTION INC.",
        "contractor_phone": "7702529056",
        "contractor_license": "GEN CONT RLCO001267",
        "job_value": 47000.0,
        "address": "2125 MARSHALLS",
    }


def test_detail_page_company_only_and_architects_skipped():
    company_only = DETAIL.replace("DWIGHT E WINKLEY <br/> ", "")
    assert accela.parse_detail(company_only)["contractor"] == "EXAMPLE CONSTRUCTION INC."
    architect = DETAIL.replace("GEN CONT  RLCO001267", "ARCH  013444")
    assert "contractor" not in accela.parse_detail(architect)
    assert accela.parse_detail("<html><body>nothing</body></html>") == {}
    country = DETAIL.replace("DWIGHT E WINKLEY <br/> EXAMPLE CONSTRUCTION INC.", "JANE DOE <br/> United States")
    assert accela.parse_detail(country)["contractor"] == "JANE DOE"
