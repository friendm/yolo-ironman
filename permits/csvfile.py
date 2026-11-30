"""Scraper for permits a city publishes as a downloadable CSV file (one per year), e.g. San Diego's
"approvals issued" files on seshat.datasd.org. The file for each year in the window is downloaded and
filtered by its date column. Exports that take a date range in the URL ({start}/{end}) are downloaded in
windows of `window_days`.
"""

from __future__ import annotations

import csv
import hashlib
import io
import logging
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, timedelta

from .arcgis import FieldMap
from .http import PoliteSession
from .models import Permit
from .socrata import _date, _float, _str, _value

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class CsvSource:
    key: str
    jurisdiction: str
    url_template: str  # may contain {year}
    fields: FieldMap
    date_field: str
    date_text_format: str | None = None  # None: ISO dates
    min_lookback_days: int = 0
    # For files with no permit number: build a stable id from these columns (prefix + short hash).
    id_parts: tuple[str, ...] = ()
    id_prefix: str = ""
    # Date-range exports: the URL has {start} and {end}, formatted with url_date_format.
    window_days: int = 0
    url_date_format: str = "%m/%d/%Y"
    skip_lines: int = 0  # title lines before the header row
    dedupe: bool = False  # some exports repeat a permit once per contact; keep the first row
    type_labels: tuple[tuple[str, str], ...] = ()  # type code -> label


def _type(source: CsvSource, code: str | None) -> str | None:
    if code and source.type_labels:
        return dict(source.type_labels).get(code, code)
    return code


def urls(source: CsvSource, since: date, until: date) -> list[str]:
    if source.window_days:
        out = []
        start = since
        while start <= until:
            end = min(until, start + timedelta(days=source.window_days - 1))
            fmt = source.url_date_format
            out.append(source.url_template.format(start=start.strftime(fmt), end=end.strftime(fmt)))
            start = end + timedelta(days=1)
        return out
    if "{year}" in source.url_template:
        return [source.url_template.format(year=y) for y in range(since.year, until.year + 1)]
    return [source.url_template]


def to_permit(source: CsvSource, row: dict) -> Permit | None:
    f = source.fields
    if source.id_parts:
        key = "|".join(str(row.get(c) or "").strip() for c in source.id_parts)
        record_id = source.id_prefix + hashlib.sha1(key.encode()).hexdigest()[:12]
    else:
        record_id = _str(_value(row, f.record_id))
    if not record_id:
        return None
    fmt = source.date_text_format
    return Permit(
        source=source.key,
        jurisdiction=source.jurisdiction,
        record_id=record_id,
        record_type=_type(source, _str(_value(row, f.record_type))),
        status=_str(_value(row, f.status)),
        opened_date=_date(_value(row, f.opened_date), fmt),
        status_date=_date(_value(row, f.status_date), fmt),
        address=_str(_value(row, f.address)),
        name=_str(_value(row, f.name)),
        description=_str(_value(row, f.description)),
        job_value=_float(_value(row, f.job_value)),
        parcel=_str(_value(row, f.parcel)),
        latitude=_float(_value(row, f.latitude)),
        longitude=_float(_value(row, f.longitude)),
        url=_str(_value(row, f.url)),
        contractor=_str(_value(row, f.contractor)),
        contractor_phone=_str(_value(row, f.contractor_phone)),
        contractor_license=_str(_value(row, f.contractor_license)),
        raw={k: v for k, v in row.items() if v not in (None, "")},
    )


def fetch(
    source: CsvSource,
    since: date,
    until: date,
    session: PoliteSession | None = None,
    limit: int | None = None,
) -> Iterator[Permit]:
    session = session or PoliteSession(delay=0.5, timeout=300)
    count = 0
    seen: set[str] = set()
    for i, url in enumerate(urls(source, since, until)):
        resp = session.get(url)
        if resp.status_code == 404 and "{year}" in source.url_template and i > 0:
            continue  # next year's file may not exist yet
        resp.raise_for_status()
        log.info("%s: %s, %d bytes", source.key, url, len(resp.content))
        text = resp.content.decode("utf-8-sig", errors="replace")
        lines = text.splitlines(keepends=True)[source.skip_lines :]
        for row in csv.DictReader(io.StringIO("".join(lines))):
            d = _date(row.get(source.date_field), source.date_text_format)
            if not d or not (since <= d <= until):
                continue
            permit = to_permit(source, row)
            if permit is None:
                continue
            if source.dedupe:
                if permit.record_id in seen:
                    continue
                seen.add(permit.record_id)
            yield permit
            count += 1
            if limit and count >= limit:
                return
