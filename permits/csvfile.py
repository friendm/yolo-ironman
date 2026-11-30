"""Scraper for permits a city publishes as a downloadable CSV file (one per year), e.g. San Diego's
"approvals issued" files on seshat.datasd.org. The file for each year in the window is downloaded and
filtered by its date column.
"""

from __future__ import annotations

import csv
import io
import logging
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date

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


def to_permit(source: CsvSource, row: dict) -> Permit | None:
    f = source.fields
    record_id = _str(_value(row, f.record_id))
    if not record_id:
        return None
    fmt = source.date_text_format
    return Permit(
        source=source.key,
        jurisdiction=source.jurisdiction,
        record_id=record_id,
        record_type=_str(_value(row, f.record_type)),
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
    for year in range(since.year, until.year + 1):
        url = source.url_template.format(year=year)
        resp = session.get(url)
        if resp.status_code == 404 and year > since.year:  # next year's file may not exist yet
            continue
        resp.raise_for_status()
        log.info("%s: %s, %d bytes", source.key, url.rsplit("/", 1)[-1], len(resp.content))
        reader = csv.DictReader(io.StringIO(resp.content.decode("utf-8-sig", errors="replace")))
        for row in reader:
            d = _date(row.get(source.date_field), source.date_text_format)
            if not d or not (since <= d <= until):
                continue
            permit = to_permit(source, row)
            if permit is None:
                continue
            yield permit
            count += 1
            if limit and count >= limit:
                return
