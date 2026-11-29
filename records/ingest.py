"""Run a scraper and merge what it returns into the Permit table."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from permits import accela, arcgis
from permits.accela import AccelaSource
from permits.models import Permit as ScrapedPermit
from permits.sources import SOURCES

from .models import IngestRun, Permit

log = logging.getLogger(__name__)

TEXT_FIELDS = ("record_type", "status", "address", "name", "description", "parcel", "url")
OTHER_FIELDS = ("opened_date", "status_date", "latitude", "longitude")


def _values(p: ScrapedPermit) -> dict:
    values = {f: (getattr(p, f) or "")[: Permit._meta.get_field(f).max_length or None] for f in TEXT_FIELDS}
    values.update({f: getattr(p, f) for f in OTHER_FIELDS})
    values["job_value"] = Decimal(str(round(p.job_value, 2))) if p.job_value is not None else None
    return values


def merge(permits: Iterable[ScrapedPermit], batch_size: int = 200) -> tuple[int, int]:
    """Upsert scraped permits. Returns (fetched, created).

    A new value replaces an old one only when it is not blank, so a source without a field
    (Accela has no job value, Gwinnett no address) never erases what another source supplied."""
    fetched = created = 0
    batch: list[ScrapedPermit] = []

    def flush():
        nonlocal created
        keys = [(p.jurisdiction, p.record_id) for p in batch]
        with transaction.atomic():
            existing = {
                (e.jurisdiction, e.record_id): e
                for e in Permit.objects.select_for_update().filter(
                    jurisdiction__in={k[0] for k in keys}, record_id__in={k[1] for k in keys}
                )
            }
            for p in batch:
                values = _values(p)
                row = existing.get((p.jurisdiction, p.record_id))
                if row is None:
                    row = Permit.objects.create(
                        jurisdiction=p.jurisdiction, record_id=p.record_id, source=p.source, raw=p.raw, **values
                    )
                    existing[(p.jurisdiction, p.record_id)] = row
                    created += 1
                    continue
                for field, value in values.items():
                    if value not in (None, ""):
                        setattr(row, field, value)
                row.source = p.source
                row.raw = {**row.raw, **p.raw}
                row.save()
        batch.clear()

    for p in permits:
        batch.append(p)
        fetched += 1
        if len(batch) >= batch_size:
            flush()
    if batch:
        flush()
    return fetched, created


def run(source_key: str, since: date, until: date) -> IngestRun:
    source = SOURCES[source_key]
    record = IngestRun.objects.create(source=source_key, since=since, until=until)
    try:
        if isinstance(source, AccelaSource):
            scraped = accela.fetch(source, since, until)
        else:
            scraped = arcgis.fetch(source, since, until)
        record.fetched, record.created = merge(scraped)
    except Exception as exc:  # recorded on the run, then re-raised for the caller
        record.error = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        record.finished_at = timezone.now()
        record.save()
    log.info("%s %s..%s: %d fetched, %d new", source_key, since, until, record.fetched, record.created)
    return record
