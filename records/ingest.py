"""Run a scraper and merge what it returns into the Permit table."""

from __future__ import annotations

import logging
import math
import time
from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal

from django.db import OperationalError, transaction
from django.db.models import Case, Count, F, Q, Subquery, Value, When
from django.db.models.functions import Coalesce
from django.utils import timezone

from permits import accela, arcgis  # noqa: F401  (tests patch accela.fetch / arcgis.fetch through here)
from permits.contractors import clean_phone, display_name, match_key
from permits.models import Permit as ScrapedPermit
from permits.privacy import scrub
from permits.sources import SOURCES, fetch, state_of

from .models import Contractor, IngestRun, Permit

log = logging.getLogger(__name__)

TEXT_FIELDS = ("record_type", "status", "address", "name", "description", "parcel", "url")
DEADLOCK_RETRIES = 3
OTHER_FIELDS = ("opened_date", "status_date", "latitude", "longitude")


def _web_url(url: str | None) -> str:
    """Only http(s) links are kept: a javascript: or data: URL from a source must never become a link."""
    url = (url or "").strip()
    return url if url.lower().startswith(("http://", "https://")) else ""


def _values(p: ScrapedPermit) -> dict:
    values = {f: (getattr(p, f) or "")[: Permit._meta.get_field(f).max_length or None] for f in TEXT_FIELDS}
    values["url"] = _web_url(values["url"])
    values.update({f: getattr(p, f) for f in OTHER_FIELDS})
    # NaN or infinity (some ArcGIS layers send them) means unknown, which the database can't store as a number.
    known = p.job_value is not None and math.isfinite(p.job_value)
    values["job_value"] = Decimal(str(round(p.job_value, 2))) if known else None
    return values


def _contractor_key(p: ScrapedPermit) -> tuple[str, str] | None:
    key = match_key(p.contractor)
    return (state_of(p.jurisdiction)[:2], key[: Contractor._meta.get_field("match_key").max_length]) if key else None


def _contractors(batch: list[ScrapedPermit], cache: dict[tuple[str, str], Contractor]) -> None:
    """Find or create the Contractor rows a batch names, before its permit transaction opens.

    Each create commits on its own and they go in one sorted order, so parallel ingests never wait on a
    contractor another ingest's long transaction has just inserted (that wait is how they deadlocked)."""
    wanted = {}
    for p in batch:
        key = _contractor_key(p)
        if key and key not in cache:
            wanted.setdefault(key, p)
    for state, key in sorted(wanted):
        name = (display_name(wanted[state, key].contractor) or key)[: Contractor._meta.get_field("name").max_length]
        cache[state, key], _ = Contractor.objects.get_or_create(state=state, match_key=key, defaults={"name": name})


def _note_contractor(p: ScrapedPermit, contractor: Contractor, updates: dict[int, dict]) -> None:
    """Collect what this permit tells us about its contractor: a phone or license it lacks, a later date."""
    seen = updates.setdefault(contractor.pk, {})
    phone = clean_phone(p.contractor_phone)
    if phone and not contractor.phone:
        seen.setdefault("phone", phone)
    license_number = (p.contractor_license or "").strip()[:100]
    if license_number and not contractor.license_number:
        seen.setdefault("license_number", license_number)
    when = p.status_date or p.opened_date
    if when and (seen.get("last_permit_date") is None or when > seen["last_permit_date"]):
        seen["last_permit_date"] = when


def _save_contractors(updates: dict[int, dict]) -> None:
    """Write the collected contractor facts, in pk order (one lock order for every parallel ingest).

    Each update only fills a blank or moves a date forward, in SQL, so it never undoes what another
    ingest wrote a moment earlier."""
    for pk in sorted(updates):
        seen = updates[pk]
        rows = Contractor.objects.filter(pk=pk)
        # Lock first: if another ingest is adding permits for this contractor, wait for it to commit, so
        # the count below (a new statement, so a fresh snapshot) includes them.
        list(rows.select_for_update().values_list("pk", flat=True))
        changes = {
            # Coalesce: a contractor whose only permit moved to another contractor in this batch has none
            # left, and a subquery over no rows is NULL, not 0.
            "permit_count": Coalesce(
                Subquery(
                    Permit.objects.filter(contractor_id=pk).values("contractor_id").annotate(n=Count("pk")).values("n")
                ),
                Value(0),
            )
        }
        for field in ("phone", "license_number"):
            if field in seen:
                changes[field] = Case(When(**{field: ""}, then=Value(seen[field])), default=F(field))
        if seen.get("last_permit_date"):
            when = seen["last_permit_date"]
            changes["last_permit_date"] = Case(
                When(Q(last_permit_date__isnull=True) | Q(last_permit_date__lt=when), then=Value(when)),
                default=F("last_permit_date"),
            )
        rows.update(**changes)


def merge(permits: Iterable[ScrapedPermit], batch_size: int = 200) -> tuple[int, int]:
    """Upsert scraped permits. Returns (fetched, created).

    A new value replaces an old one only when it is not blank, so a source without a field
    (Accela has no job value, Gwinnett no address) never erases what another source supplied."""
    fetched = created = 0
    batch: list[ScrapedPermit] = []
    contractors: dict[tuple[str, str], Contractor] = {}

    def flush():
        # A safety net: if parallel ingests still collide, Postgres cancels one transaction with a
        # deadlock error. Nothing of it was saved, so the batch is simply written again.
        nonlocal created
        for attempt in range(1, DEADLOCK_RETRIES + 1):
            try:
                created += write_batch()
                break
            except OperationalError as exc:
                if "deadlock" not in str(exc).lower() or attempt == DEADLOCK_RETRIES:
                    raise
                log.warning("deadlock merging a batch; retrying (%d)", attempt)
                time.sleep(attempt)
        batch.clear()

    def write_batch() -> int:
        new = 0
        _contractors(batch, contractors)
        keys = [(p.jurisdiction, p.record_id) for p in batch]
        updates: dict[int, dict] = {}
        with transaction.atomic():
            existing = {
                (e.jurisdiction, e.record_id): e
                for e in Permit.objects.select_for_update().filter(
                    jurisdiction__in={k[0] for k in keys}, record_id__in={k[1] for k in keys}
                )
            }
            for p in batch:
                values = _values(p)
                key = _contractor_key(p)
                if key is not None:
                    values["contractor"] = contractors[key]
                    _note_contractor(p, contractors[key], updates)
                row = existing.get((p.jurisdiction, p.record_id))
                if row is None:
                    row = Permit.objects.create(
                        jurisdiction=p.jurisdiction, record_id=p.record_id, source=p.source, raw=scrub(p.raw), **values
                    )
                    existing[(p.jurisdiction, p.record_id)] = row
                    new += 1
                    continue
                for field, value in values.items():
                    if value not in (None, ""):
                        setattr(row, field, value)
                row.source = p.source
                row.raw = scrub({**row.raw, **p.raw})
                row.save()
            _save_contractors(updates)
        return new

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
