"""Scraper for "permits issued" reports a county posts as PDFs (Gwinnett weekly, DeKalb monthly).

An index page links each period's PDF. Each report states its period and lists one block per permit
in labelled columns. Lines are split on the report's own labels, which works however the columns are
spaced. Each county's layout has its own parser below.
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
class PdfReportSource:
    key: str
    jurisdiction: str
    index_url: str
    link_pattern: str  # regex an <a href> must match to be a report
    report_format: str  # key into FORMATS: "gwinnett", "dekalb", "fayette" or "douglas"
    # Reports are posted after the period they cover, so always look back at least this far.
    min_lookback_days: int = 21
    # Whether the index lists the newest report first (the scan reads newest first either way).
    newest_first: bool = True
    # When links all look alike (/DocumentCenter/View/123), a regex the link's text must match too.
    link_text_pattern: str | None = None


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


def _pdf(pdf_bytes: bytes) -> io.BytesIO:
    # Some files arrive with stray bytes (an HTML <script> tag) before the PDF header.
    start = pdf_bytes.find(b"%PDF")
    return io.BytesIO(pdf_bytes[start:] if start > 0 else pdf_bytes)


def report_text(pdf_bytes: bytes) -> str:
    with pdfplumber.open(_pdf(pdf_bytes)) as pdf:
        return "\n".join(page.extract_text(layout=True) or "" for page in pdf.pages)


Word = dict  # pdfplumber word: {"text", "x0", "x1", "top", ...}


def report_words(pdf_bytes: bytes) -> list[list[Word]]:
    """Each page's words with their positions, for reports whose cells wrap onto several lines."""
    with pdfplumber.open(_pdf(pdf_bytes)) as pdf:
        return [page.extract_words() for page in pdf.pages]


def parse_gwinnett(text: str) -> tuple[date | None, date | None, list[dict[str, str]]]:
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


def gwinnett_to_permit(source: PdfReportSource, rec: dict[str, str], url: str) -> Permit:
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
        contractor=rec.get("CONTRACTOR") or None,
        raw=rec,
    )


# DeKalb: "Date Range Between 9/1/2026 And 9/30/2026", then blocks starting "APNO:".
DK_PERIOD = re.compile(r"Date Range Between\s+(\d{1,2}/\d{1,2}/\d{4})\s+And\s+(\d{1,2}/\d{1,2}/\d{4})")
DK_LABELS = [
    "APNO:",
    "Site Property:",
    "Issue Date:",
    "Subdivision:",
    "Sq. Ft:",
    "Structure Type:",
    "Landlot District:",
    "Work Type:",
    "Declared Value:",
    "Property Type:",
    "Calculated Value:",
    "Owner:",
    "Contractor:",
    "AP Type:",
    "Type of residence:",
]
DK_LABEL_RE = re.compile("|".join(re.escape(label) for label in DK_LABELS))
DK_NOISE = re.compile(r"Print Date:|Page \d+ of \d+|Department of Planning|^Permits Issued$|Date Range Between")
# Owners are often private individuals; their names and mailing addresses aren't kept.
DK_DROP = {"Owner"}


def parse_dekalb(text: str) -> tuple[date | None, date | None, list[dict[str, str]]]:
    period = DK_PERIOD.search(text)
    start, end = (_date(period.group(1)), _date(period.group(2))) if period else (None, None)
    records: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    ap_type = ""
    after_site = False  # the line after "Site Property:" holds the city, state and ZIP
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or DK_NOISE.search(line):
            continue
        matches = list(DK_LABEL_RE.finditer(line))
        if not matches:
            if current is not None and after_site:
                current["Site Property"] = f"{current.get('Site Property', '')}, {line.rstrip('-').strip()}".strip(", ")
            after_site = False
            continue
        after_site = False
        for i, m in enumerate(matches):
            label = m.group(0).rstrip(":")
            value = line[m.end() : matches[i + 1].start() if i + 1 < len(matches) else len(line)].strip()
            if label == "AP Type":
                ap_type = value
                continue
            if label == "APNO":
                current = {"APNO": value, "AP Type": ap_type}
                records.append(current)
                continue
            if current is None or label in DK_DROP or not value or current.get(label):
                continue
            current[label] = value
            if label == "Site Property":
                after_site = True
    return start, end, records


def dekalb_to_permit(source: PdfReportSource, rec: dict[str, str], url: str) -> Permit:
    work = rec.get("Work Type")
    structure = rec.get("Structure Type")
    record_type = " - ".join(v for v in (structure, work) if v) or None
    declared = _money(rec.get("Declared Value"))
    calculated = _money(rec.get("Calculated Value"))
    sqft = rec.get("Sq. Ft")
    description = "; ".join(
        v
        for v in (
            rec.get("Property Type") and f"Class: {rec['Property Type']}",
            sqft and sqft != "0" and f"{sqft} sq ft",
            rec.get("Contractor") and f"Contractor: {rec['Contractor']}",
        )
        if v
    )
    return Permit(
        source=source.key,
        jurisdiction=source.jurisdiction,
        record_id=rec["APNO"],
        record_type=record_type,
        status="Issued",
        status_date=_date(rec.get("Issue Date")),
        address=rec.get("Site Property") or None,
        name=rec.get("Subdivision") or None,
        description=description or None,
        job_value=declared or calculated or None,
        url=url,
        contractor=rec.get("Contractor") or None,
        raw=rec,
    )


# Fayette: "From 12/1/2026 to 12/12/2026", then a heading per permit type and one line per permit:
# "RADD-12-26-079716 345 STONEHAVEN 12/2/2026 <owner> <phone> <contractor> <phone> $55,772.00 637".
FY_PERIOD = re.compile(r"From\s+(\d{1,2}/\d{1,2}/\d{4})\s+to\s+(\d{1,2}/\d{1,2}/\d{4})")
FY_ROW = re.compile(
    r"^(?P<id>[A-Z]{3,5}-\d{2}-\d{2}-\d+)\s+(?:(?P<address>.+?)\s+)?(?P<issued>\d{1,2}/\d{1,2}/\d{4})\s*(?P<people>.*?)"
    r"\s*(?P<value>\$[\d,]+\.\d{2})\s+(?P<sqft>[\d,]+)$"
)
PHONE = re.compile(r"\(?\b\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}\b")
FY_NOISE = re.compile(r"^(Totals For|Permits\s+Issued|Permit #|From \d|\d{1,2}/\d{1,2}/\d{4} \d)")


def _people(text: str) -> tuple[str, str, str]:
    """'<owner> <phone> <contractor> <phone>' -> (owner, contractor, contractor phone).

    The phones are the only reliable separators. With fewer than two, who is who can't be told apart,
    so no contractor is taken (an owner's name must never be mistaken for one)."""
    phones = list(PHONE.finditer(text))
    if len(phones) < 2:
        return "", "", ""
    owner = text[: phones[0].start()].strip()
    contractor = text[phones[0].end() : phones[1].start()].strip()
    return owner, contractor, phones[1].group(0)


def parse_fayette(text: str) -> tuple[date | None, date | None, list[dict[str, str]]]:
    period = FY_PERIOD.search(text)
    start, end = (_date(period.group(1)), _date(period.group(2))) if period else (None, None)
    records: list[dict[str, str]] = []
    heading = ""
    for raw_line in text.splitlines():
        line = " ".join(raw_line.split())
        if not line or FY_NOISE.search(line) or re.match(r"^Pages? \d", line):
            continue
        m = FY_ROW.match(line)
        if not m:
            if not re.search(r"\d{1,2}/\d{1,2}/\d{4}", line):
                heading = line  # "RES Addition Covered Deck"
            continue
        owner, contractor, phone = _people(m["people"])
        # Owner-builders (the owner pulls the permit as their own contractor) are private individuals.
        if contractor and contractor.lower() == owner.lower():
            contractor, phone = "", ""
        records.append(
            {
                "Permit #": m["id"],
                "Permit Type": heading,
                "Location Address": m["address"] or "",
                "Issue Date": m["issued"],
                "Contractor": contractor,
                "Contractor Phone": phone,
                "Valuation": m["value"],
                "Sq. Ft": m["sqft"],
            }
        )
    return start, end, records


def fayette_to_permit(source: PdfReportSource, rec: dict[str, str], url: str) -> Permit:
    sqft = rec.get("Sq. Ft")
    record_type = rec.get("Permit Type") or None
    if record_type:
        record_type = re.sub(
            r"^(RES|COM)\s+", lambda m: "Residential - " if m[1] == "RES" else "Commercial - ", record_type
        )
    return Permit(
        source=source.key,
        jurisdiction=source.jurisdiction,
        record_id=rec["Permit #"],
        record_type=record_type,
        status="Issued",
        status_date=_date(rec.get("Issue Date")),
        address=rec.get("Location Address") or None,
        description=f"{sqft} sq ft" if sqft and sqft != "0" else None,
        job_value=_money(rec.get("Valuation")) or None,
        url=url,
        contractor=rec.get("Contractor") or None,
        contractor_phone=rec.get("Contractor Phone") or None,
        raw=rec,
    )


# Douglas: "Building Permits with Permit Square Footage", one row per permit whose cells wrap onto several
# lines, so words are placed in columns by position. Left edges (points) of each column, from the header.
DG_COLUMNS = (
    ("Permit Num", 0),
    ("Permit Type", 65),
    ("Permit Status", 130),
    ("Issued Date", 200),
    ("Description", 258),
    ("Completed Date", 333),
    ("Address", 386),
    ("Valuation", 458),
    ("Lot", 512),
    ("PIN", 543),
    ("Subdivision", 582),
    ("Contractor", 624),
    ("Phone", 700),
    ("Sq Ft", 745),
)
DG_PERIOD = re.compile(r"Date Range \(inclusive\):\s*\w{3} (\w{3} \d{2} \d{4}) to \w{3} (\w{3} \d{2} \d{4})")
DG_ID = re.compile(r"^\d{5,}-DC$")
DG_TYPES = {
    "TOWER": "Cell Tower / Co-location",
    "ACC-COM": "Commercial Accessory Building",
    "BLDG-COM": "Commercial Building",
    "ELEC-COM": "Commercial Electrical",
    "HVAC-COM": "Commercial Heating",
    "PLBG-COM": "Commercial Plumbing",
    "DEMO": "Demolition",
    "FIRE-RES": "Fire Restoration",
    "ACC-RES": "Residential Accessory Building",
    "BLDG-RES": "Residential Building",
    "ELEC-RES": "Residential Electrical",
    "HVAC-RES": "Residential Heating",
    "PLBG-RES": "Residential Plumbing",
    "SWIM-RES": "Residential Swimming Pool",
    "RETAIN": "Retaining Wall",
    "BLDG-SN": "Sign",
}


def _column(x0: float) -> str:
    name = DG_COLUMNS[0][0]
    for label, left in DG_COLUMNS:
        if x0 >= left:
            name = label
    return name


def parse_douglas(pages: list[list[Word]]) -> tuple[date | None, date | None, list[dict[str, str]]]:
    first_page = " ".join(w["text"] for w in pages[0]) if pages else ""
    period = DG_PERIOD.search(first_page)
    start = end = None
    if period:
        start, end = (datetime.strptime(g, "%b %d %Y").date() for g in period.groups())
    records: list[dict[str, str]] = []
    for words in pages:
        header = [w for w in words if w["text"] == "Num" and w["x0"] < 65]
        body_top = header[0]["top"] + 12 if header else 0  # skips the header's second line too
        cells: dict[str, list[str]] | None = None
        line_top: dict[str, float] = {}
        for w in sorted(words, key=lambda w: (round(w["top"]), w["x0"])):
            if w["top"] <= body_top:
                continue
            if w["text"] == "Total" and w["x0"] < 65:
                break  # "Total Permits: 221" ends the report
            if w["x0"] < 65 and DG_ID.match(w["text"]):
                cells, line_top = {}, {}
                records.append(cells)  # type: ignore[arg-type]
            if cells is None:
                continue  # a row carried over from the previous page; its first line had the details
            # Cells keep their lines ("Duston Rogers" / "Rogers Mechanical Contractors"): words on the
            # same line join with a space, a new line starts a new entry.
            col = _column(w["x0"])
            lines = cells.setdefault(col, [])
            if lines and abs(line_top[col] - w["top"]) < 3:
                lines[-1] += " " + w["text"]
            else:
                lines.append(w["text"])
                line_top[col] = w["top"]
    return start, end, [{k: "\n".join(v) for k, v in cells.items()} for cells in records]


# Words that mark a company name, to tell "Kyle Crisp" (contact) from "Kendale Design/Build ... LLC".
BUSINESS_WORDS = re.compile(
    r"\b(LLC|L\.L\.C|Inc|Corp|Co|Company|Contractors?|Construction|Services|Plumbing|Electric(al)?|Heating|"
    r"Cooling|Mechanical|Builders?|Homes|Roofing|Pools?|Group|Enterprises?|Communications|Solutions|"
    r"Renovations?|Restoration|Design|Market|Signs?|Air|Companies|Remodeling|Demolition|HVAC)\b",
    re.I,
)


# "Kyle Crisp", "ROBERT DAVIS", "Noel Gonzalez-": name words of three letters or more, or a middle initial
# (so "TE Certified" and "ARCO DB" aren't taken for people).
PERSON = re.compile(r"^[A-Z][A-Za-z'.-]{2,}(?: [A-Z]\.?)?(?: [A-Z][A-Za-z'.-]{2,}){1,2}$")


def douglas_contractor(cell: str) -> str:
    """The company when the cell is "<contact person>" then "<company>"; else the whole cell.

    Only a first line (or two) that reads as a person's name ("Kyle Crisp") is split off, and only when
    the rest names a business; company names that simply wrap ("Midland" / "Communications, Inc") stay whole."""
    lines = [line.strip() for line in cell.split("\n") if line.strip()]
    for i in (1, 2):
        if i >= len(lines):
            break
        head, rest = " ".join(lines[:i]), " ".join(lines[i:])
        # The company part must start with its own name ("Rogers Mechanical"), not a trade word
        # ("Construction Company" after "Moeller Purcell" is one wrapped name).
        starts_generic = BUSINESS_WORDS.match(rest)
        if (
            PERSON.match(head)
            and not BUSINESS_WORDS.search(head)
            and BUSINESS_WORDS.search(rest)
            and not starts_generic
        ):
            return rest
    return " ".join(lines)


def douglas_to_permit(source: PdfReportSource, rec: dict[str, str], url: str) -> Permit:
    contractor = douglas_contractor(rec.get("Contractor", ""))
    rec = {k: " ".join(v.split()) for k, v in rec.items()}
    code = rec.get("Permit Type", "")
    sqft = rec.get("Sq Ft")
    description = "; ".join(v for v in (rec.get("Description"), sqft and sqft != "0" and f"{sqft} sq ft") if v)
    return Permit(
        source=source.key,
        jurisdiction=source.jurisdiction,
        record_id=rec["Permit Num"],
        record_type=DG_TYPES.get(code, code) or None,
        status=rec.get("Permit Status") or None,
        status_date=_iso(rec.get("Issued Date")),
        address=rec.get("Address") or None,
        name=rec.get("Subdivision") or None,
        description=description or None,
        job_value=_money(rec.get("Valuation")) or None,
        parcel=(rec.get("PIN") or "").replace(" ", "") or None,
        url=url,
        contractor=contractor or None,
        contractor_phone=re.sub(r"\D", "", rec.get("Phone", "")) or None,
        raw=rec,
    )


def _iso(text: str | None) -> date | None:
    try:
        return date.fromisoformat((text or "").strip()[:10])
    except ValueError:
        return None


# format -> (parser, record -> Permit, what the parser reads: the report's "text" or its "words")
FORMATS = {
    "gwinnett": (parse_gwinnett, gwinnett_to_permit, "text"),
    "dekalb": (parse_dekalb, dekalb_to_permit, "text"),
    "fayette": (parse_fayette, fayette_to_permit, "text"),
    "douglas": (parse_douglas, douglas_to_permit, "words"),
}


def report_links(source: PdfReportSource, html: str) -> list[str]:
    seen: dict[str, None] = {}
    for href, text in re.findall(r'<a\b[^>]*?href="([^"]+)"[^>]*>(.*?)</a>', html, re.S | re.I):
        href = href.replace("&amp;", "&")
        if source.link_text_pattern and not re.search(source.link_text_pattern, re.sub(r"<[^>]+>", "", text)):
            continue
        if re.search(source.link_pattern, href):
            url = urljoin(source.index_url, href.split("?", 1)[0])
            seen.setdefault(url, None)
    return list(seen)


def fetch(
    source: PdfReportSource,
    since: date,
    until: date,
    session: PoliteSession | None = None,
    limit: int | None = None,
) -> Iterator[Permit]:
    """Yield permits issued in [since, until] from every linked report whose period overlaps it.

    Link names follow no fixed pattern, so each report is downloaded and its period read from the text.
    Reports are read newest first, and the scan stops after two that end before `since`."""
    parse, to_permit, reads = FORMATS[source.report_format]
    read = report_text if reads == "text" else report_words
    session = session or PoliteSession(delay=1.0)
    resp = session.get(source.index_url)
    resp.raise_for_status()
    links = report_links(source, resp.text)
    if not source.newest_first:
        links.reverse()
    log.info("%s: %d report links", source.key, len(links))
    count = 0
    older = 0
    for url in links:
        pdf = session.get(url)
        pdf.raise_for_status()
        start, end, records = parse(read(pdf.content))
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
