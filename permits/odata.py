"""Scraper for permit APIs that speak OData query options ($filter, $orderby, $top, $skip), e.g. Arlington
County's open-data API (datahub-v2.arlingtonva.us). Rows are plain JSON objects; fields map with the same
FieldMap as the other scrapers.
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
class ODataSource:
    key: str
    jurisdiction: str
    url: str
    fields: FieldMap
    date_field: str
    order_field: str  # a unique column, so pages don't overlap
    page_size: int = 1000
    min_lookback_days: int = 0


def build_filter(source: ODataSource, since: date | None, until: date | None) -> str | None:
    parts = []
    if since:
        parts.append(f"{source.date_field} ge {since.isoformat()}T00:00:00Z")
    if until:
        parts.append(f"{source.date_field} lt {(until + timedelta(days=1)).isoformat()}T00:00:00Z")
    return " and ".join(parts) or None


def to_permit(source: ODataSource, row: dict) -> Permit | None:
    f = source.fields
    record_id = _str(_value(row, f.record_id))
    if not record_id:
        return None
    return Permit(
        source=source.key,
        jurisdiction=source.jurisdiction,
        record_id=record_id,
        record_type=_str(_value(row, f.record_type)),
        status=_str(_value(row, f.status)),
        opened_date=_date(_value(row, f.opened_date)),
        status_date=_date(_value(row, f.status_date)),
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
    source: ODataSource,
    since: date | None = None,
    until: date | None = None,
    session: PoliteSession | None = None,
    limit: int | None = None,
) -> Iterator[Permit]:
    session = session or PoliteSession(delay=0.5)
    flt = build_filter(source, since, until)
    count = 0
    skip = 0
    while True:
        params = {"$top": source.page_size, "$skip": skip, "$orderby": source.order_field}
        if flt:
            params["$filter"] = flt
        resp = session.get(source.url, params=params)
        resp.raise_for_status()
        rows = resp.json()
        if isinstance(rows, dict):  # some OData servers wrap rows as {"value": [...]}
            if "error" in rows:
                raise RuntimeError(f"{source.key}: {rows['error']}")
            rows = rows.get("value", [])
        for row in rows:
            permit = to_permit(source, row)
            if permit is None:
                continue
            yield permit
            count += 1
            if limit and count >= limit:
                return
        if len(rows) < source.page_size:
            return
        skip += len(rows)
