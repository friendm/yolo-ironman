"""Scraper for weekly permit reports a city posts as Excel files, e.g. Houston's "Sold Permits" eReports.

An index page links one .xlsx per week (some links go through Office's online viewer; the real file is
its `src` parameter). Each sheet has a few title lines, a header row, then one permit per row. Rows are
kept by their own permit date. Files are uploaded to a dated folder (`files/2026-11/`), never before the
week they cover, so files in folders older than the window are skipped without downloading.
"""

from __future__ import annotations

import io
import logging
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime
from html import unescape
from urllib.parse import parse_qs, unquote, urljoin, urlparse

import openpyxl

from .http import PoliteSession
from .models import Permit

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class XlsxReportSource:
    key: str
    jurisdiction: str
    index_url: str
    # Header name -> Permit field. The header row is the first row whose first cell is `header_first`.
    columns: dict[str, str] = field(default_factory=dict)
    header_first: str = ""
    id_prefix: str = ""
    city_state: str = ""  # appended to addresses, e.g. "HOUSTON, TX"
    min_lookback_days: int = 21


XLSX_HREF = re.compile(r'href="([^"]+?\.xlsx[^"]*)"', re.I)
UPLOAD_MONTH = re.compile(r"/files/(\d{4})-(\d{2})/")


def report_links(source: XlsxReportSource, html: str) -> list[str]:
    links: list[str] = []
    for href in XLSX_HREF.findall(html):
        href = unescape(href)
        if "officeapps.live.com" in href:
            href = parse_qs(urlparse(href).query).get("src", [""])[0]
        href = urljoin(source.index_url, unquote(href).replace(" ", "%20"))
        if href.lower().endswith(".xlsx") and href not in links:
            links.append(href)
    return links


def upload_month(url: str) -> date | None:
    m = UPLOAD_MONTH.search(url)
    return date(int(m.group(1)), int(m.group(2)), 1) if m else None


def _date(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        for fmt in ("%Y/%m/%d", "%m/%d/%Y", "%Y-%m-%d"):
            try:
                return datetime.strptime(value.strip(), fmt).date()
            except ValueError:
                continue
    return None


def _text(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def read_rows(content: bytes, header_first: str) -> Iterator[dict[str, object]]:
    wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    for ws in wb.worksheets:
        header: list[str] | None = None
        for row in ws.iter_rows(values_only=True):
            if header is None:
                if row and _text(row[0]) == header_first:
                    header = [_text(c) or "" for c in row]
                continue
            if not any(c not in (None, "") for c in row):
                continue
            yield dict(zip(header, row, strict=False))


def to_permit(source: XlsxReportSource, row: dict[str, object], url: str) -> Permit | None:
    vals: dict[str, object] = {}
    for col, attr in source.columns.items():
        vals[attr] = row.get(col)
    record_id = _text(vals.get("record_id"))
    issued = _date(vals.get("status_date"))
    if not record_id or not issued:
        return None  # footnote lines
    address = _text(vals.get("address"))
    zip_code = _text(vals.get("zip"))
    if address and source.city_state:
        address = f"{address}, {source.city_state}" + (f" {zip_code}" if zip_code else "")
    return Permit(
        source=source.key,
        jurisdiction=source.jurisdiction,
        record_id=source.id_prefix + record_id,
        record_type=_text(vals.get("record_type")),
        status="Issued",
        status_date=issued,
        address=address,
        description=_text(vals.get("description")),
        url=url,
        contractor=_text(vals.get("contractor")),
        raw={
            k: (v.isoformat() if isinstance(v, (date, datetime)) else v) for k, v in row.items() if v not in (None, "")
        },
    )


def fetch(
    source: XlsxReportSource,
    since: date,
    until: date,
    session: PoliteSession | None = None,
    limit: int | None = None,
) -> Iterator[Permit]:
    session = session or PoliteSession(delay=1.0)
    resp = session.get(source.index_url)
    resp.raise_for_status()
    links = report_links(source, resp.text)
    log.info("%s: %d report links", source.key, len(links))
    floor = date(since.year, since.month, 1)
    count = 0
    for url in links:
        month = upload_month(url)
        if month and month < floor:
            continue
        r = session.get(url)
        if r.status_code == 404:
            log.warning("%s: %s is missing", source.key, url)
            continue
        r.raise_for_status()
        for row in read_rows(r.content, source.header_first):
            permit = to_permit(source, row, url)
            if permit is None or not (since <= permit.status_date <= until):
                continue
            yield permit
            count += 1
            if limit and count >= limit:
                return
