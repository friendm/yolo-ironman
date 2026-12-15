"""Run a scraper and merge what it returns into the Permit table."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from permits import accela, arcgis  # noqa: F401  (tests patch accela.fetch / arcgis.fetch through here)
from permits.contractors import clean_phone, display_name, match_key
from permits.models import Permit as ScrapedPermit
from permits.privacy import scrub
from permits.sources import SOURCES, fetch, state_of

from .models import Contractor, IngestRun, Permit

log = logging.getLogger(__name__)

TEXT_FIELDS = ("record_type", "status", "address", "name", "description", "parcel", "url")
OTHER_FIELDS = ("opened_date", "status_date", "latitude", "longitude")


def _web_url(url: str | None) -> str:
    """Only http(s) links are kept: a javascript: or data: URL from a source must never become a link."""
    url = (url or "").strip()
    return url if url.lower().startswith(("http://", "https://")) else ""


def _values(p: ScrapedPermit) -> dict:
    values = {f: (getattr(p, f) or "")[: Permit._meta.get_field(f).max_length or None] for f in TEXT_FIELDS}
    values["url"] = _web_url(values["url"])
    values.update({f: getattr(p, f) for f in OTHER_FIELDS})
    values["job_value"] = Decimal(str(round(p.job_value, 2))) if p.job_value is not None else None
    return values


def _contractor(p: ScrapedPermit, cache: dict[tuple[str, str], Contractor]) -> Contractor | None:
    """The Contractor row for a scraped permit's contractor, created on first sight; None if it names none."""
    key = match_key(p.contractor)
    if not key:
        return None
    state = state_of(p.jurisdiction)[:2]
    contractor = cache.get((state, key))
    if contractor is None:
        name = (display_name(p.contractor) or key)[: Contractor._meta.get_field("name").max_length]
        contractor, _ = Contractor.objects.get_or_create(
            state=state, match_key=key[: Contractor._meta.get_field("match_key").max_length], defaults={"name": name}
        )
        cache[(state, key)] = contractor
    changed = False
    phone = clean_phone(p.contractor_phone)
    if phone and not contractor.phone:
        contractor.phone, changed = phone, True
    license_number = (p.contractor_license or "").strip()[:100]
    if license_number and not contractor.license_number:
        contractor.license_number, changed = license_number, True
    when = p.status_date or p.opened_date
    if when and (contractor.last_permit_date is None or when > contractor.last_permit_date):
        contractor.last_permit_date, changed = when, True
    if changed:
        contractor.save(update_fields=["phone", "license_number", "last_permit_date"])
    return contractor


def merge(permits: Iterable[ScrapedPermit], batch_size: int = 200) -> tuple[int, int]:
    """Upsert scraped permits. Returns (fetched, created).

    A new value replaces an old one only when it is not blank, so a source without a field
    (Accela has no job value, Gwinnett no address) never erases what another source supplied."""
    fetched = created = 0
    batch: list[ScrapedPermit] = []
    contractors: dict[tuple[str, str], Contractor] = {}

    def flush():
        nonlocal created
        keys = [(p.jurisdiction, p.record_id) for p in batch]
        touched: set[int] = set()
        with transaction.atomic():
            existing = {
                (e.jurisdiction, e.record_id): e
                for e in Permit.objects.select_for_update().filter(
                    jurisdiction__in={k[0] for k in keys}, record_id__in={k[1] for k in keys}
                )
            }
            for p in batch:
                values = _values(p)
                contractor = _contractor(p, contractors)
                if contractor is not None:
                    values["contractor"] = contractor
                    touched.add(contractor.pk)
                row = existing.get((p.jurisdiction, p.record_id))
                if row is None:
                    row = Permit.objects.create(
                        jurisdiction=p.jurisdiction, record_id=p.record_id, source=p.source, raw=scrub(p.raw), **values
                    )
                    existing[(p.jurisdiction, p.record_id)] = row
                    created += 1
                    continue
                for field, value in values.items():
                    if value not in (None, ""):
                        setattr(row, field, value)
                row.source = p.source
                row.raw = scrub({**row.raw, **p.raw})
                row.save()
            for contractor_id in touched:
                count = Permit.objects.filter(contractor_id=contractor_id).count()
                Contractor.objects.filter(pk=contractor_id).update(permit_count=count)
        batch.clear()

    for p in permits:
        batch.append(p)
        fetched += 1
        if len(batch) >= batch_size:
            flush()
    if batch:
        flush()
    return fetched, created


def _known_details(source) -> set[str]:
    """Record ids whose detail pages were already read (they have a contractor): not fetched again."""
    if not getattr(source, "detail_pages", False):
        return set()
    recent = timezone.localdate() - timedelta(days=120)
    return set(
        Permit.objects.filter(source=source.key, contractor__isnull=False, first_seen_at__date__gte=recent).values_list(
            "record_id", flat=True
        )
    )


def run(source_key: str, since: date, until: date) -> IngestRun:
    source = SOURCES[source_key]
    record = IngestRun.objects.create(source=source_key, since=since, until=until)
    try:
        known = _known_details(source)
        scraped = fetch(source, since, until, known=known) if known else fetch(source, since, until)
        record.fetched, record.created = merge(scraped)
    except Exception as exc:  # recorded on the run, then re-raised for the caller
        record.error = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        record.finished_at = timezone.now()
        record.save()
    log.info("%s %s..%s: %d fetched, %d new", source_key, since, until, record.fetched, record.created)
    return record
