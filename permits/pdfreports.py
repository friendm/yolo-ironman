"""Scraper for permit reports a county posts as PDFs, one per week (Gwinnett's "Building Permits Issued").

The index page links each week's PDF. A report starts "PERMITS ISSUED BETWEEN <start> AND <end>" and
lists one block per permit, each opening with "CASE NUMBER ... ISSUED ON ... PROJECT: ...", then
labelled fields in three columns. The text is split on those labels, which works however the columns
are spaced.
"""

from __future__ import annotations

import io
import logging
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime
from urllib.parse import urljoin

import pdfplumber

from .http import PoliteSession
from .models import Permit

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class WeeklyPdfSource:
    key: str
    jurisdiction: str
    index_url: str
    link_pattern: str  # regex an <a href> must match to be a weekly report
    # Reports are posted days after the week they cover, so always look back at least this far.
    min_lookback_days: int = 21


PERIOD = re.compile(r"PERMITS ISSUED BETWEEN\s+(\d{1,2}/\d{1,2}/\d{4})\s+AND\s+(\d{1,2}/\d{1,2}/\d{4})")
CASE_LINE = re.compile(
    r"CASE NUMBER\s+(?P<case>\S+)\s+PARCEL #\s*(?P<parcel>.*?)\s+ISSUED ON\s+(?P<issued>\d{1,2}/\d{1,2}/\d{4})"
    r"\s+PROJECT:\s*(?P<project>.*)$"
)
# Labels in the order they can appear on a line; the value of each runs to the next label.
LABELS = [
    "CENSUS CODE:",
    "CENSUS TRACT:",
    "CONTRACTOR:",
    "ZONING DISTRICT:",
    "NO. OF UNITS:",
    "ESTIMATED COST:",
    "LOT:",
    "BLOCK:",
    "Sewer/Septic:",
    "HEATED AREA:",
    "UNHEATED AREA:",
    "SUBDIVISION:",
    "ST ADDRESS, CITY:",
    "TENANT:",
    "COMM/RES:",
    "USE OF CONST.:",
    "USE:",
    "City Limit (TNC",
    "TYPE OF WORK:",
    "ONLY):",
]
LABEL_RE = re.compile("|".join(re.escape(label) for label in LABELS))
# Footer and header lines that sit between permit blocks.
NOISE = re.compile(r"TOTAL PERMITS ISSUED|REPORT: BUILDING PERMITS ISSUED|PRINTED ON:|^\s*Page \d+")


def _date(text: str | None) -> date | None:
    if not text:
        return None
    try:
        return datetime.strptime(text.strip(), "%m/%d/%Y").date()
    except ValueError:
        return None


def _money(text: str | None) -> float | None:
    if not text:
        return None
    m = re.search(r"[\d,]+(?:\.\d+)?", text)
    return float(m.group(0).replace(",", "")) if m else None


def split_labels(line: str) -> list[tuple[str, str]]:
    """'CENSUS CODE: 434 Deck CONTRACTOR: ACME LLC ZONING DISTRICT:' -> [(label, value), ...]."""
    out = []
    matches = list(LABEL_RE.finditer(line))
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(line)
        out.append((m.group(0), line[m.end() : end].strip()))
    return out


def report_text(pdf_bytes: bytes) -> str:
    # Some files arrive with stray bytes (an HTML <script> tag) before the PDF header.
    start = pdf_bytes.find(b"%PDF")
    data = pdf_bytes[start:] if start > 0 else pdf_bytes
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return "\n".join(page.extract_text(layout=True) or "" for page in pdf.pages)


def parse_report(text: str) -> tuple[date | None, date | None, list[dict[str, str]]]:
    """Return the report's period and one dict of fields per permit."""
    period = PERIOD.search(text)
    start, end = (_date(period.group(1)), _date(period.group(2))) if period else (None, None)
    records: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    in_header = False  # between a CASE NUMBER line and its CENSUS CODE line (project name may wrap)
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or NOISE.search(line):
            continue
        m = CASE_LINE.search(line)
        if m:
            current = {
                "CASE NUMBER": m["case"],
                "PARCEL #": m["parcel"].strip(),
                "ISSUED ON": m["issued"],
                "PROJECT": m["project"].strip(),
            }
            records.append(current)
            in_header = True
            continue
        if current is None:
            continue
        pairs = split_labels(line)
        if not pairs:
            if in_header:
                rest = line
                # Long case numbers wrap: "COMBLD2025-" on the CASE line, "02616" first on the next.
                if current["CASE NUMBER"].endswith("-"):
                    m_tail = re.match(r"(\d+)\s*(.*)$", rest)
                    if m_tail:
                        current["CASE NUMBER"] += m_tail.group(1)
                        rest = m_tail.group(2)
                if rest:
                    current["PROJECT"] = f"{current['PROJECT']} {rest}".strip()
            continue
        in_header = False
        for label, value in pairs:
            key = label.rstrip(":").strip()
            # A column can repeat a label (Sewer/Septic appears twice); keep the first non-empty value.
            if value and not current.get(key):
                current[key] = value
    return start, end, records


def to_permit(source: WeeklyPdfSource, rec: dict[str, str], url: str) -> Permit:
    census = rec.get("CENSUS CODE", "")
    record_type = re.sub(r"^\S+\s+", "", census).strip() if re.match(r"^\S+\s", census) else census
    comm_res = rec.get("COMM/RES")
    use = rec.get("USE")
    description = "; ".join(
        v for v in (rec.get("TYPE OF WORK"), use and f"Use: {use}", comm_res and f"Class: {comm_res}") if v
    )
    return Permit(
        source=source.key,
        jurisdiction=source.jurisdiction,
        record_id=rec["CASE NUMBER"],
        record_type=record_type or None,
        status="Issued",
        status_date=_date(rec.get("ISSUED ON")),
        address=rec.get("ST ADDRESS, CITY") or None,
        name=rec.get("PROJECT") or None,
        description=description or None,
        job_value=_money(rec.get("ESTIMATED COST")),
        parcel=rec.get("PARCEL #") or None,
        url=url,
        raw=rec,
    )


def report_links(source: WeeklyPdfSource, html: str) -> list[str]:
    seen: dict[str, None] = {}
    for href in re.findall(r'href="([^"]+)"', html):
        href = href.replace("&amp;", "&")
        if re.search(source.link_pattern, href):
            url = urljoin(source.index_url, href.split("?", 1)[0])
            seen.setdefault(url, None)
    return list(seen)


def fetch(
    source: WeeklyPdfSource,
    since: date,
    until: date,
    session: PoliteSession | None = None,
    limit: int | None = None,
) -> Iterator[Permit]:
    """Yield permits issued in [since, until] from every linked report whose period overlaps it.

    Link names follow no fixed pattern, so each report is downloaded and its period read from the text.
    The index lists reports newest first, so the scan stops after two reports that end before `since`."""
    session = session or PoliteSession(delay=1.0)
    resp = session.get(source.index_url)
    resp.raise_for_status()
    links = report_links(source, resp.text)
    log.info("%s: %d report links", source.key, len(links))
    count = 0
    older = 0
    for url in links:
        pdf = session.get(url)
        pdf.raise_for_status()
        start, end, records = parse_report(report_text(pdf.content))
        log.info("%s: %s covers %s..%s, %d permits", source.key, url.rsplit("/", 1)[-1], start, end, len(records))
        if end and end < since:
            older += 1
            if older >= 2:
                return
            continue
        if start and start > until:
            continue
        for rec in records:
            permit = to_permit(source, rec, url)
            if permit.status_date and not (since <= permit.status_date <= until):
                continue
            yield permit
            count += 1
            if limit and count >= limit:
                return
