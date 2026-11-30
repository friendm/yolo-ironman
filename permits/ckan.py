"""Scraper for CKAN open-data portals' datastore (Boston, San Antonio, Pittsburgh's WPRDC, San Jose).

Where the date column sorts correctly as stored (a timestamp, a date, or ISO text) the window is filtered
on the server with datastore_search_sql. Otherwise (`date_text_format` set) the whole resource is read and
rows are filtered here, which suits small resources such as San Jose's "last 30 days".
"""

from __future__ import annotations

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
class CkanSource:
    key: str
    jurisdiction: str
    host: str  # e.g. data.boston.gov
    resource_id: str
    fields: FieldMap
    date_field: str
    # Text dates that don't sort (e.g. "9/1/2026 12:00:00 AM"): give the format; filtering happens client-side.
    date_text_format: str | None = None
    address_parts: tuple[str, ...] = ()
    min_lookback_days: int = 0
    page_size: int = 1000

    @property
    def api(self) -> str:
        return f"https://{self.host}/api/3/action"


def to_permit(source: CkanSource, row: dict) -> Permit | None:
    f = source.fields
    record_id = _str(_value(row, f.record_id))
    if not record_id:
        return None
    address = _str(_value(row, f.address))
    if source.address_parts:
        address = _str(" ".join(str(row.get(p) or "") for p in source.address_parts)) or address
    fmt = source.date_text_format
    return Permit(
        source=source.key,
        jurisdiction=source.jurisdiction,
        record_id=record_id,
        record_type=_str(_value(row, f.record_type)),
        status=_str(_value(row, f.status)),
        opened_date=_date(_value(row, f.opened_date), fmt),
        status_date=_date(_value(row, f.status_date), fmt),
        address=address,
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
        raw={k: v for k, v in row.items() if k != "_full_text"},
    )


def _call(session: PoliteSession, source: CkanSource, action: str, params: dict) -> dict:
    resp = session.get(f"{source.api}/{action}", params=params)
    resp.raise_for_status()
    data = resp.json()
    if not data.get("success"):
        raise RuntimeError(f"CKAN error from {source.host}: {data.get('error')}")
    return data["result"]


def sql_for(source: CkanSource, since: date, until: date, offset: int) -> str:
    col = '"' + source.date_field.replace('"', '""') + '"'
    end = (until + timedelta(days=1)).isoformat()
    return (
        f"SELECT * FROM \"{source.resource_id}\" WHERE {col} >= '{since.isoformat()}' AND {col} < '{end}' "
        f'ORDER BY "_id" LIMIT {source.page_size} OFFSET {offset}'
    )


def fetch(
    source: CkanSource,
    since: date,
    until: date,
    session: PoliteSession | None = None,
    limit: int | None = None,
) -> Iterator[Permit]:
    session = session or PoliteSession(delay=0.5)
    count = 0
    offset = 0
    while True:
        if source.date_text_format:
            result = _call(
                session,
                source,
                "datastore_search",
                {"resource_id": source.resource_id, "limit": source.page_size, "offset": offset, "sort": "_id"},
            )
        else:
            result = _call(session, source, "datastore_search_sql", {"sql": sql_for(source, since, until, offset)})
        rows = result.get("records", [])
        log.info("%s: offset %d, %d rows", source.key, offset, len(rows))
        for row in rows:
            permit = to_permit(source, row)
            if permit is None:
                continue
            if source.date_text_format and not (permit.status_date and since <= permit.status_date <= until):
                continue
            yield permit
            count += 1
            if limit and count >= limit:
                return
        if len(rows) < source.page_size:
            return
        offset += len(rows)
