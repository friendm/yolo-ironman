"""Scraper for Socrata open-data datasets (the SODA API: https://<domain>/resource/<id>.json).

Most large US cities publish permits this way. A source names its dataset, the date column to filter on,
and which columns fill each normalized field (the same FieldMap the ArcGIS scraper uses).
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from .arcgis import FieldMap
from .http import PoliteSession
from .models import Permit

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class SocrataSource:
    key: str
    jurisdiction: str
    domain: str  # e.g. data.cityofchicago.org
    dataset: str  # four-by-four id, e.g. ydr8-5enu
    fields: FieldMap
    date_field: str  # column used for --since/--until filtering
    # Some datasets keep dates as text; give its strftime format (e.g. "%m/%d/%y") to filter by exact strings.
    date_text_format: str | None = None
    # Columns joined with spaces to make the address, when the dataset splits it up.
    address_parts: tuple[str, ...] = ()
    # Extra SoQL condition ANDed onto every query.
    where: str | None = None
    page_size: int = 5000
    # Datasets that run behind are always fetched at least this far back by the daily ingest.
    min_lookback_days: int = 0
    # For datasets that each hold one kind of permit: the type to use when a row has none.
    record_type: str | None = None
    # Datasets listing typed contacts (Chicago: contact_1_type / contact_1_name ... contact_15_*):
    # (type column pattern, name column pattern, how many). The contractor is the first contact whose
    # type mentions CONTRACTOR, a general contractor first.
    contractor_contacts: tuple[str, str, int] | None = None
    # Datasets whose contractor column lists several names: split on this and keep the first.
    contractor_split: str | None = None

    @property
    def resource_url(self) -> str:
        return f"https://{self.domain}/resource/{self.dataset}.json"


def _value(row: dict[str, Any], names: Any) -> Any:
    if not names:
        return None
    for name in (names,) if isinstance(names, str) else names:
        v = row.get(name)
        if isinstance(v, dict):  # Socrata URL and location columns are objects
            v = v.get("url") or v.get("human_address")
        if v not in (None, "") and str(v).strip():
            return v
    return None


def _date(value: Any, text_format: str | None = None) -> date | None:
    if not value:
        return None
    text = str(value).strip().removesuffix("Z")
    for fmt in ((text_format,) if text_format else ()) + ("%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(str(value).replace(",", "").replace("$", ""))
    except ValueError:
        return None


def _str(value: Any) -> str | None:
    if value is None:
        return None
    text = " ".join(str(value).split())
    return text or None


def _contractor(source: SocrataSource, row: dict[str, Any]) -> str | None:
    if source.contractor_contacts:
        type_col, name_col, count = source.contractor_contacts
        contacts = [
            (str(row.get(type_col.format(i)) or "").upper(), _str(row.get(name_col.format(i))))
            for i in range(1, count + 1)
        ]
        contractors = [(t, n) for t, n in contacts if n and "CONTRACTOR" in t]
        general = [n for t, n in contractors if "GENERAL" in t]
        return (general or [n for _, n in contractors] or [None])[0]
    value = _str(_value(row, source.fields.contractor))
    if value and source.contractor_split:
        value = value.split(source.contractor_split)[0].strip() or None
    return value


def to_permit(source: SocrataSource, row: dict[str, Any]) -> Permit | None:
    f = source.fields
    record_id = _str(_value(row, f.record_id))
    if not record_id:
        return None
    address = _str(_value(row, f.address))
    if source.address_parts:
        address = _str(" ".join(str(row.get(p) or "") for p in source.address_parts)) or address
    return Permit(
        source=source.key,
        jurisdiction=source.jurisdiction,
        record_id=record_id,
        record_type=_str(_value(row, f.record_type)) or source.record_type,
        status=_str(_value(row, f.status)),
        opened_date=_date(_value(row, f.opened_date), source.date_text_format),
        status_date=_date(_value(row, f.status_date), source.date_text_format),
        address=address,
        name=_str(_value(row, f.name)),
        description=_str(_value(row, f.description)),
        job_value=_float(_value(row, f.job_value)),
        parcel=_str(_value(row, f.parcel)),
        latitude=_float(_value(row, f.latitude)),
        longitude=_float(_value(row, f.longitude)),
        url=_str(_value(row, f.url)),
        contractor=_contractor(source, row),
        contractor_phone=_str(_value(row, f.contractor_phone)),
        contractor_license=_str(_value(row, f.contractor_license)),
        raw=row,
    )


def build_where(source: SocrataSource, since: date | None, until: date | None) -> str | None:
    parts = []
    col = source.date_field
    if since and until and source.date_text_format:
        days = [since + timedelta(days=i) for i in range((until - since).days + 1)]
        values = ", ".join(f"'{d.strftime(source.date_text_format)}'" for d in days)
        parts.append(f"{col} in ({values})")
    else:
        if since:
            parts.append(f"{col} >= '{since.isoformat()}T00:00:00'")
        if until:
            parts.append(f"{col} < '{(until + timedelta(days=1)).isoformat()}T00:00:00'")
    if source.where:
        parts.append(f"({source.where})")
    return " AND ".join(parts) or None


def fetch(
    source: SocrataSource,
    since: date | None = None,
    until: date | None = None,
    session: PoliteSession | None = None,
    limit: int | None = None,
) -> Iterator[Permit]:
    """Yield the dataset's permits in the date window, paging with $offset in a stable order."""
    session = session or PoliteSession(delay=0.5)
    where = build_where(source, since, until)
    offset = 0
    count = 0
    while True:
        params = {"$limit": source.page_size, "$offset": offset, "$order": ":id"}
        if where:
            params["$where"] = where
        resp = session.get(source.resource_url, params=params)
        resp.raise_for_status()
        rows = resp.json()
        if isinstance(rows, dict):  # SODA errors come back as an object
            raise RuntimeError(f"Socrata error from {source.domain}/{source.dataset}: {rows}")
        log.info("%s: offset %d, %d rows", source.key, offset, len(rows))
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
        offset += len(rows)
