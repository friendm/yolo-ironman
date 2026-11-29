"""The normalized permit record every source produces."""

from __future__ import annotations

import dataclasses
from datetime import date
from typing import Any

FIELDS = [
    "source",
    "jurisdiction",
    "record_id",
    "record_type",
    "status",
    "opened_date",
    "status_date",
    "address",
    "name",
    "description",
    "job_value",
    "parcel",
    "latitude",
    "longitude",
    "url",
]


@dataclasses.dataclass
class Permit:
    source: str
    jurisdiction: str
    record_id: str
    record_type: str | None = None
    status: str | None = None
    opened_date: date | None = None
    status_date: date | None = None
    address: str | None = None
    name: str | None = None
    description: str | None = None
    job_value: float | None = None
    parcel: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    url: str | None = None
    # Everything the source returned, keyed by its own column names.
    raw: dict[str, Any] = dataclasses.field(default_factory=dict)

    def row(self) -> dict[str, Any]:
        """Flat dict of the normalized fields, dates as ISO strings."""
        out: dict[str, Any] = {}
        for name in FIELDS:
            value = getattr(self, name)
            out[name] = value.isoformat() if isinstance(value, date) else value
        return out
