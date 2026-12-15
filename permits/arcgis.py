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


# An attribute name, or several to try in order (the first that isn't blank wins).
Attr = str | tuple[str, ...] | None


@dataclass(frozen=True)
class FieldMap:
    """Which of the layer's attribute names fill each normalized field."""

    record_id: str
    record_type: Attr = None
    status: Attr = None
    opened_date: Attr = None
    status_date: Attr = None
    address: Attr = None
    name: Attr = None
    description: Attr = None
    job_value: Attr = None
    parcel: Attr = None
    latitude: Attr = None
    longitude: Attr = None
    url: Attr = None
    contractor: Attr = None
    contractor_phone: Attr = None
    contractor_license: Attr = None


@dataclass(frozen=True)
class ArcGISSource:
    key: str
    jurisdiction: str
    layer_url: str  # e.g. https://services5.arcgis.com/<org>/arcgis/rest/services/<name>/FeatureServer/0
    fields: FieldMap
    date_field: str  # attribute used for --since/--until filtering
    order_field: str = "ObjectId"
    page_size: int = 2000
    # Further layers with the same fields (e.g. one layer per permit category), fetched after layer_url.
    extra_layer_urls: tuple[str, ...] = ()
    # When the layer gives no record type, name it from the record number's prefix (the part before "-").
    type_by_prefix: tuple[tuple[str, str], ...] = ()
    # Attributes joined with spaces to make the address, when the layer splits it up.
    address_parts: tuple[str, ...] = ()
    # An attribute naming each row's jurisdiction, for regional layers; overrides `jurisdiction` when set.
    jurisdiction_field: str | None = None
    # Raw jurisdiction_field values -> names (e.g. "CHARLOTTE" -> "City of Charlotte"); others are title-cased.
    jurisdiction_names: tuple[tuple[str, str], ...] = ()
    # Request only these attributes (e.g. to leave out owner phone numbers and emails); empty means all.
    out_fields: tuple[str, ...] = ()
    # Layers that run behind are always fetched at least this far back by the daily ingest.
    min_lookback_days: int = 0
    # Some layers keep dates as text; give its strftime format (e.g. "%m/%d/%Y") to filter by exact strings.
    date_text_format: str | None = None
    # For layers with one "primary contact" of varying role: (role attribute, roles that are contractors).
    # The contact's name and phone fill the contractor fields only for those roles; for anyone else (an
    # owner, a homeowner-applicant) they're dropped from the record entirely.
    contractor_when: tuple[str, tuple[str, ...]] | None = None

    @property
    def layer_urls(self) -> tuple[str, ...]:
        return (self.layer_url, *self.extra_layer_urls)


def _to_date(value: Any, text_format: str | None = None) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, int | float):  # esriFieldTypeDate: epoch milliseconds, UTC
        return datetime.fromtimestamp(value / 1000, UTC).date()
    if isinstance(value, str):  # esriFieldTypeDateOnly ("2026-11-27") or a text date in `text_format`
        try:
            if text_format:
                return datetime.strptime(value.strip(), text_format).date()
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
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

    def get(names: Attr) -> Any:
        if not names:
            return None
        for name in (names,) if isinstance(names, str) else names:
            value = attrs.get(name)
            if value not in (None, ""):
                return value
        return None

    if source.contractor_when:
        role_attr, roles = source.contractor_when
        if str(attrs.get(role_attr) or "").strip() not in roles:
            private = {
                n
                for names in (f.contractor, f.contractor_phone)
                if names
                for n in ((names,) if isinstance(names, str) else names)
            }
            attrs = {k: v for k, v in attrs.items() if k not in private}
    record_id = str(attrs[f.record_id]).strip()
    record_type = _to_str(get(f.record_type))
    if not record_type and source.type_by_prefix:
        record_type = dict(source.type_by_prefix).get(record_id.split("-", 1)[0].upper())
    address = _to_str(get(f.address))
    if source.address_parts:
        joined = " ".join(str(attrs.get(p) or "").strip() for p in source.address_parts)
        address = " ".join(joined.split()) or address
    jurisdiction = source.jurisdiction
    raw_jurisdiction = _to_str(attrs.get(source.jurisdiction_field)) if source.jurisdiction_field else None
    if raw_jurisdiction:
        if source.jurisdiction_names:
            names = dict(source.jurisdiction_names)
            raw_jurisdiction = names.get(raw_jurisdiction.upper(), raw_jurisdiction.title())
        jurisdiction = f"{raw_jurisdiction}, {source.jurisdiction}"
    return Permit(
        source=source.key,
        jurisdiction=jurisdiction,
        record_id=record_id,
        record_type=record_type,
        status=_to_str(get(f.status)),
        opened_date=_to_date(get(f.opened_date), source.date_text_format),
        status_date=_to_date(get(f.status_date), source.date_text_format),
        address=address,
        name=_to_str(get(f.name)),
        description=_to_str(get(f.description)),
        job_value=_to_float(get(f.job_value)),
        parcel=_to_str(get(f.parcel)),
        latitude=_to_float(get(f.latitude)),
        longitude=_to_float(get(f.longitude)),
        url=_to_str(get(f.url)),
        contractor=_to_str(get(f.contractor)),
        contractor_phone=_to_str(get(f.contractor_phone)),
        contractor_license=_to_str(get(f.contractor_license)),
        raw=attrs,
    )


def fetch(
    source: ArcGISSource,
    since: date | None = None,
    until: date | None = None,
    session: PoliteSession | None = None,
    limit: int | None = None,
) -> Iterator[Permit]:
    """Yield every permit in the source's layers within the date window, paging with resultOffset."""
    session = session or PoliteSession()
    if source.date_text_format and since and until:
        days = [date.fromordinal(d) for d in range(since.toordinal(), until.toordinal() + 1)]
        where = f"{source.date_field} IN ({', '.join(repr(d.strftime(source.date_text_format)) for d in days)})"
    else:
        where = build_where(source.date_field, since, until)
    seen = 0
    for layer_url in source.layer_urls:
        for permit in _fetch_layer(source, layer_url, where, session):
            yield permit
            seen += 1
            if limit and seen >= limit:
                return


def _fetch_layer(source: ArcGISSource, layer_url: str, where: str, session: PoliteSession) -> Iterator[Permit]:
    offset = 0
    while True:
        params = {
            "where": where,
            "outFields": ",".join(source.out_fields) or "*",
            "returnGeometry": "false",
            "orderByFields": source.order_field,
            "resultOffset": offset,
            "resultRecordCount": source.page_size,
            "f": "json",
        }
        resp = session.get(f"{layer_url}/query", params=params)
        resp.raise_for_status()
        data = resp.json()
        if "error" in data:
            raise RuntimeError(f"ArcGIS error from {layer_url}: {data['error']}")
        features = data.get("features", [])
        log.info("%s: %s offset %d, %d features", source.key, layer_url.rsplit("/", 1)[-1], offset, len(features))
        for feature in features:
            yield to_permit(source, feature["attributes"])
        # exceededTransferLimit is the server's "there is more"; an empty page also ends it.
        if not features or not data.get("exceededTransferLimit"):
            return
        offset += len(features)
