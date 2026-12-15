"""Scraper for Accela Citizen Access (ACA) record search pages.

ACA is an ASP.NET WebForms site. A search is a full-page postback of the search form with
`__EVENTTARGET` set to the search button; results come back in a grid of 10 rows a page, and
each further page is another postback to that grid's "Next >" link.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Container, Iterator
from dataclasses import dataclass, field
from datetime import date, datetime
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, Tag

from .http import PoliteSession
from .models import Permit

log = logging.getLogger(__name__)

FORM = "ctl00$PlaceHolderMain$generalSearchForm$"
SEARCH_BUTTON = "ctl00$PlaceHolderMain$btnNewSearch"
GRID_ID = re.compile(r"gdvPermitList$")
POSTBACK = re.compile(r"__doPostBack\('([^']+)','([^']*)'\)")
DATE_FORMAT = "%m/%d/%Y"


class AccelaError(RuntimeError):
    pass


class LoginRequired(AccelaError):
    """The agency only lets signed-in users search this module."""


@dataclass(frozen=True)
class AccelaSource:
    key: str
    jurisdiction: str
    agency: str  # path segment on aca-prod.accela.com, e.g. ATLANTA_GA
    module: str = "Building"
    host: str = "https://aca-prod.accela.com"
    # Does the General Search form have Start/End date fields?
    supports_date_range: bool = True
    # Extra general-search fields sent with every search, keyed by the field's short name
    # (e.g. {"ddlGSPermitType": "Building/Commercial/NA/NA"}).
    fixed_fields: dict[str, str] = field(default_factory=dict)
    # Without date fields, the fetch searches each of these permit types (option values of the
    # form's Permit Type dropdown) and pages back until it passes --since.
    permit_types: tuple[str, ...] = ()
    # Read each record's detail page for its Licensed Professional (the contractor: company, state license,
    # phone) and cost of construction. One extra request per record; records whose type contains one of
    # detail_skip_words (licenses, tree cases ...) are not read.
    detail_pages: bool = False
    detail_skip_words: tuple[str, ...] = ()

    @property
    def search_url(self) -> str:
        return f"{self.host}/{self.agency}/Cap/CapHome.aspx?module={self.module}&TabName={self.module}"


@dataclass
class ResultPage:
    rows: list[dict[str, str]]
    links: list[str | None]
    total_text: str | None
    next_target: str | None
    soup: BeautifulSoup


def form_fields(soup: BeautifulSoup) -> dict[str, str]:
    """The values a browser would post for the page's form, before any button is pressed."""
    form = soup.find("form")
    if not isinstance(form, Tag):
        raise AccelaError("no form on page")
    data: dict[str, str] = {}
    for el in form.find_all("input"):
        name = el.get("name")
        kind = (el.get("type") or "text").lower()
        if not name or kind in ("submit", "button", "image", "reset", "file"):
            continue
        if kind in ("checkbox", "radio"):
            if el.has_attr("checked"):
                data[name] = el.get("value", "on")
            continue
        data[name] = el.get("value", "")
    for el in form.find_all("select"):
        name = el.get("name")
        if not name:
            continue
        opt = el.find("option", selected=True) or el.find("option")
        data[name] = opt.get("value", opt.get_text()) if opt else ""
    for el in form.find_all("textarea"):
        if el.get("name"):
            data[el["name"]] = el.get_text()
    return data


def needs_login(soup: BeautifulSoup) -> bool:
    if soup.find("iframe", src=re.compile(r"login-panel", re.I)):
        return not soup.find(attrs={"name": SEARCH_BUTTON}) and not _search_form_present(soup)
    return False


def _search_form_present(soup: BeautifulSoup) -> bool:
    return bool(soup.find(attrs={"name": re.compile(re.escape(FORM))}))


def page_error(soup: BeautifulSoup) -> str | None:
    for sel in (
        ".ACA_Message_Error",
        ".ACA_Error_Label",
        "#ctl00_PlaceHolderMain_messageBar",
    ):
        el = soup.select_one(sel)
        if el:
            text = el.get_text(" ", strip=True)
            if text:
                return text
    return None


def _cell_text(td: Tag) -> str:
    return re.sub(r"\s+", " ", td.get_text(" ", strip=True)).strip()


def parse_results(soup: BeautifulSoup, base_url: str) -> ResultPage:
    """Read the records grid: one dict per row, keyed by the grid's own column headers."""
    grid = soup.find("table", id=GRID_ID)
    if not isinstance(grid, Tag):
        return ResultPage([], [], None, None, soup)

    header: list[str] | None = None
    rows: list[dict[str, str]] = []
    links: list[str | None] = []
    for tr in grid.find_all("tr", recursive=False) or grid.find_all("tr"):
        classes = " ".join(tr.get("class") or [])
        if "ACA_TabRow_Header" in classes or (header is None and tr.find("th")):
            cells = tr.find_all(["th", "td"], recursive=False)
            header = [_cell_text(c) for c in cells]
            continue
        if header is None or not re.search(r"ACA_TabRow_(Odd|Even)", classes):
            continue
        cells = tr.find_all("td", recursive=False)
        row = {h: _cell_text(c) for h, c in zip(header, cells, strict=False) if h}
        if not any(row.values()):
            continue
        link = None
        for a in tr.find_all("a", href=True):
            if "CapDetail.aspx" in a["href"]:
                link = urljoin(base_url, a["href"])
                break
        rows.append(row)
        links.append(link)

    total = None
    for el in soup.find_all(string=re.compile(r"Showing \d+-\d+ of")):
        total = el.strip()
        break

    next_target = None
    for a in grid.find_all("a", href=True):
        if a.get_text(strip=True).lower().startswith("next"):
            m = POSTBACK.search(a["href"])
            if m:
                next_target = m.group(1)
            break
    return ResultPage(rows, links, total, next_target, soup)


def _parse_date(text: str | None) -> date | None:
    if not text:
        return None
    try:
        return datetime.strptime(text.strip(), DATE_FORMAT).date()
    except ValueError:
        return None


def _first(row: dict[str, str], *names: str) -> str | None:
    for name in names:
        value = row.get(name)
        if value:
            return value
    return None


def to_permit(source: AccelaSource, row: dict[str, str], link: str | None) -> Permit:
    record_id = _first(row, "Record Number", "Permit Number", "Record #")
    if not record_id:
        raise AccelaError(f"row without a record number: {row}")
    return Permit(
        source=source.key,
        jurisdiction=source.jurisdiction,
        record_id=record_id,
        record_type=_first(row, "Record Type", "Permit Type", "Type"),
        status=_first(row, "Status"),
        opened_date=_parse_date(_first(row, "Date", "Opened Date", "Application Date")),
        address=_first(row, "Address", "Location"),
        name=_first(row, "Permit Name", "Project Name", "Name"),
        description=_first(row, "Description"),
        url=link,
        raw=row,
    )


class AccelaClient:
    def __init__(self, source: AccelaSource, session: PoliteSession | None = None):
        self.source = source
        self.session = session or PoliteSession(delay=2.0)
        parts = urlsplit(source.search_url)
        self.origin = f"{parts.scheme}://{parts.netloc}"

    def _soup(self, html: str) -> BeautifulSoup:
        return BeautifulSoup(html, "lxml")

    def _post(self, data: dict[str, str]) -> BeautifulSoup:
        # ACA refuses postbacks without these ("Potential cross-site request forgery attacks").
        headers = {"Referer": self.source.search_url, "Origin": self.origin}
        resp = self.session.post(self.source.search_url, data=data, headers=headers)
        resp.raise_for_status()
        return self._soup(resp.text)

    def open_search(self) -> BeautifulSoup:
        resp = self.session.get(self.source.search_url)
        resp.raise_for_status()
        soup = self._soup(resp.text)
        if needs_login(soup) or not _search_form_present(soup):
            raise LoginRequired(f"{self.source.agency} requires signing in to search {self.source.module} records")
        return soup

    def search_pages(self, fields: dict[str, str], max_pages: int | None = None) -> Iterator[ResultPage]:
        """Run one search and yield each page of results."""
        soup = self.open_search()
        data = form_fields(soup)
        for short, value in {**self.source.fixed_fields, **fields}.items():
            data[FORM + short] = value
        data["__EVENTTARGET"] = SEARCH_BUTTON
        data["__EVENTARGUMENT"] = ""
        soup = self._post(data)
        pages = 0
        while True:
            err = page_error(soup)
            page = parse_results(soup, self.source.search_url)
            if not page.rows and err:
                raise AccelaError(f"{self.source.agency}: {err}")
            log.info(
                "%s: page %d, %d rows (%s)",
                self.source.key,
                pages + 1,
                len(page.rows),
                page.total_text,
            )
            yield page
            pages += 1
            if not page.next_target or (max_pages and pages >= max_pages):
                return
            data = form_fields(soup)
            data["__EVENTTARGET"] = page.next_target
            data["__EVENTARGUMENT"] = ""
            soup = self._post(data)

    def search(self, fields: dict[str, str], max_pages: int | None = None) -> Iterator[Permit]:
        for page in self.search_pages(fields, max_pages=max_pages):
            for row, link in zip(page.rows, page.links, strict=True):
                yield to_permit(self.source, row, link)


def date_fields(start: date, end: date) -> dict[str, str]:
    return {
        "txtGSStartDate": start.strftime(DATE_FORMAT),
        "txtGSEndDate": end.strftime(DATE_FORMAT),
    }


def _by_day(client: AccelaClient, since: date, until: date) -> Iterator[Permit]:
    """One search per day, so no single search runs into a result cap."""
    day = since
    while day <= until:
        yield from client.search(date_fields(day, day))
        day = date.fromordinal(day.toordinal() + 1)


def _by_type_newest_first(client: AccelaClient, since: date, until: date) -> Iterator[Permit]:
    """For agencies without date fields: search each permit type and page back through its results,
    which ACA lists newest first, until a whole page is older than `since`."""
    if not client.source.permit_types:
        raise AccelaError(f"{client.source.agency} has no date search and no permit_types configured")
    for permit_type in client.source.permit_types:
        for page in client.search_pages({"ddlGSPermitType": permit_type}):
            permits = [to_permit(client.source, row, link) for row, link in zip(page.rows, page.links, strict=True)]
            for permit in permits:
                if permit.opened_date and since <= permit.opened_date <= until:
                    yield permit
            dates = [p.opened_date for p in permits if p.opened_date]
            if dates and max(dates) < since:
                break


# A state license line at the end of the block, e.g. "GEN CONT  RLCO001267" or "ELEC CONT  EN216417".
LICENSE_LINE = re.compile(r"^([A-Z][A-Z /&.-]*?)\s{2,}(\S+)$")
CITY_LINE = re.compile(r",\s*[A-Z]{2},?\s*\d{5}")
COUNTRY_LINES = {"UNITED STATES", "USA", "US", "UNITED STATES OF AMERICA"}
# "GA, United States", "Atlanta, GA", "ATLANTA, GA, USA": a place, not a company.
LOCATION_LINE = re.compile(r"^([A-Za-z .'-]+,\s*)?[A-Z]{2}(,\s*(United States|USA|US))?$", re.I)
NOT_CONTRACTORS = ("ARCH", "ENGINEER", "PROF ENG", "LANDSCAPE ARCH")


def parse_detail(html: str) -> dict[str, str | float | None]:
    """Contractor name, phone, license and cost of construction from a CapDetail page."""
    soup = BeautifulSoup(html, "lxml")
    out: dict[str, str | float | None] = {}
    table = soup.find("table", id="tbl_licensedps")
    if table is not None:
        cell = table.find_all("td")[1] if len(table.find_all("td")) > 1 else table
        phones = []
        for phone_table in cell.find_all("table"):
            label = phone_table.find("td")
            number = phone_table.find("div", class_="ACA_PhoneNumberLTR")
            if number and label and "fax" not in label.get_text().lower():
                phones.append(number.get_text(strip=True))
            phone_table.extract()
        lines = [x.strip() for x in cell.get_text("\n").split("\n") if x.strip()]
        license_class = license_number = None
        if lines and (m := LICENSE_LINE.match(lines[-1])):
            license_class, license_number = m.group(1).strip(), m.group(2)
            lines = lines[:-1]
        lines = [" ".join(x.split()) for x in lines]
        lines = [x for x in lines if x.upper() not in COUNTRY_LINES and not LOCATION_LINE.match(x)]
        names: list[str] = []
        for line in lines:
            if CITY_LINE.search(line) or re.match(r"^\d", line) or re.fullmatch(r"[\w-]*\d[\w-]*", line):
                break
            names.append(line)
        is_designer = bool(license_class and license_class.upper().startswith(NOT_CONTRACTORS))
        if names and not is_designer:
            out["contractor"] = names[1] if len(names) > 1 else names[0]
            out["contractor_phone"] = phones[0] if phones else None
            out["contractor_license"] = f"{license_class} {license_number}" if license_number else None
    text = soup.get_text("\n")
    if m := re.search(r"(?:Project|Work) Location:?\s*\n\s*([^\n*]+)", text):
        out["address"] = " ".join(m.group(1).split()) or None
    if m := re.search(r"Cost of Construction\s*\(\$\)\s*:\s*\$?([\d,]+(?:\.\d+)?)", text):
        out["job_value"] = float(m.group(1).replace(",", ""))
    return out


def _add_details(client: AccelaClient, permit: Permit) -> None:
    source = client.source
    kind = (permit.record_type or "").lower()
    if not permit.url or any(w.lower() in kind for w in source.detail_skip_words):
        return
    try:
        resp = client.session.get(permit.url)
        resp.raise_for_status()
    except Exception as exc:  # a detail page failing shouldn't lose the permit
        log.warning("%s: detail page for %s failed: %s", source.key, permit.record_id, exc)
        return
    details = parse_detail(resp.text)
    permit.contractor = details.get("contractor") or permit.contractor  # type: ignore[assignment]
    permit.contractor_phone = details.get("contractor_phone") or permit.contractor_phone  # type: ignore[assignment]
    permit.contractor_license = details.get("contractor_license") or permit.contractor_license  # type: ignore[assignment]
    if not permit.address and details.get("address"):
        permit.address = details["address"]  # type: ignore[assignment]
    if permit.job_value is None and details.get("job_value"):
        permit.job_value = details["job_value"]  # type: ignore[assignment]


def fetch(
    source: AccelaSource,
    since: date,
    until: date,
    session: PoliteSession | None = None,
    limit: int | None = None,
    known: Container[str] = (),
) -> Iterator[Permit]:
    """Yield each permit opened in [since, until] once. Detail pages aren't read again for `known` record
    ids (already stored with their contractor), so the daily look-back doesn't re-crawl them."""
    client = AccelaClient(source, session)
    sweep = _by_day if source.supports_date_range else _by_type_newest_first
    seen: set[str] = set()
    found: list[Permit] = []
    for permit in sweep(client, since, until):
        if permit.record_id in seen:
            continue
        seen.add(permit.record_id)
        if not source.detail_pages:
            yield permit
        else:
            found.append(permit)  # detail pages are read after the search, so they can't disturb its paging
        if limit and len(seen) >= limit:
            break
    for permit in found:
        if permit.record_id not in known:
            _add_details(client, permit)
        yield permit
