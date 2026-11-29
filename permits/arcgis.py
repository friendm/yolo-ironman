"""Scraper for ArcGIS REST feature layers (FeatureServer/MapServer `.../query`)."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from .http import PoliteSession
from .models import Permit

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class FieldMap:
    """Which of the layer's attribute names fill each normalized field."""

    record_id: str
    record_type: str | None = None
    status: str | None = None
    opened_date: str | None = None
    status_date: str | None = None
    address: str | None = None
    name: str | None = None
    description: str | None = None
    job_value: str | None = None
    parcel: str | None = None
    latitude: str | None = None
    longitude: str | None = None
    url: str | None = None


@dataclass(frozen=True)
class ArcGISSource:
    key: str
    jurisdiction: str
    layer_url: str  # e.g. https://services5.arcgis.com/<org>/arcgis/rest/services/<name>/FeatureServer/0
    fields: FieldMap
    date_field: str  # attribute used for --since/--until filtering
    order_field: str = "ObjectId"
    page_size: int = 2000


def _to_date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, int | float):  # esriFieldTypeDate: epoch milliseconds, UTC
        return datetime.fromtimestamp(value / 1000, UTC).date()
    return None


def _to_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def build_where(date_field: str, since: date | None, until: date | None) -> str:
    """SQL-92 where clause for a date window; `until` is inclusive."""
    parts = []
    if since:
        parts.append(f"{date_field} >= DATE '{since.isoformat()}'")
    if until:
        parts.append(f"{date_field} < DATE '{date.fromordinal(until.toordinal() + 1).isoformat()}'")
    return " AND ".join(parts) or "1=1"


def to_permit(source: ArcGISSource, attrs: dict[str, Any]) -> Permit:
    f = source.fields

    def get(name: str | None) -> Any:
        return attrs.get(name) if name else None

    return Permit(
        source=source.key,
        jurisdiction=source.jurisdiction,
        record_id=str(attrs[f.record_id]).strip(),
        record_type=_to_str(get(f.record_type)),
        status=_to_str(get(f.status)),
        opened_date=_to_date(get(f.opened_date)),
        status_date=_to_date(get(f.status_date)),
        address=_to_str(get(f.address)),
        name=_to_str(get(f.name)),
        description=_to_str(get(f.description)),
        job_value=_to_float(get(f.job_value)),
        parcel=_to_str(get(f.parcel)),
        latitude=_to_float(get(f.latitude)),
        longitude=_to_float(get(f.longitude)),
        url=_to_str(get(f.url)),
        raw=attrs,
    )


def fetch(
    source: ArcGISSource,
    since: date | None = None,
    until: date | None = None,
    session: PoliteSession | None = None,
    limit: int | None = None,
) -> Iterator[Permit]:
    """Yield every permit in the layer within the date window, paging with resultOffset."""
    session = session or PoliteSession(delay=0.5)
    where = build_where(source.date_field, since, until)
    offset = 0
    seen = 0
    while True:
        params = {
            "where": where,
            "outFields": "*",
            "returnGeometry": "false",
            "orderByFields": source.order_field,
            "resultOffset": offset,
            "resultRecordCount": source.page_size,
            "f": "json",
        }
        resp = session.get(f"{source.layer_url}/query", params=params)
        resp.raise_for_status()
        data = resp.json()
        if "error" in data:
            raise RuntimeError(f"ArcGIS error from {source.layer_url}: {data['error']}")
        features = data.get("features", [])
        log.info("%s: offset %d, %d features", source.key, offset, len(features))
        for feature in features:
            yield to_permit(source, feature["attributes"])
            seen += 1
            if limit and seen >= limit:
                return
        # exceededTransferLimit is the server's "there is more"; an empty page also ends it.
        if not features or not data.get("exceededTransferLimit"):
            return
        offset += len(features)
