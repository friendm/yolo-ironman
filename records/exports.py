"""CSV rows of permits with their lead types and contractor, shared by the export command and Pro downloads."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from datetime import timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from permits.leads import TARGETS, targets_for

from .models import Permit

COLUMNS = [
    "targets",
    "jurisdiction",
    "date",
    "record_id",
    "record_type",
    "status",
    "address",
    "contractor",
    "contractor_phone",
    "contractor_license",
    "job_value",
    "description",
    "url",
]


def recent(days: int):
    cutoff = timezone.localdate() - timedelta(days=days)
    qs = Permit.objects.filter(Q(opened_date__gte=cutoff) | Q(status_date__gte=cutoff))
    for word in settings.DIGEST_EXCLUDE_TYPE_WORDS:
        qs = qs.exclude(record_type__icontains=word)
    return qs


# A cell starting with one of these is read as a formula by Excel and Sheets (CSV injection).
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(value):
    """Text that a spreadsheet would run as a formula gets a leading apostrophe, so it stays text."""
    if isinstance(value, str) and value.startswith(_FORMULA_START):
        return "'" + value
    return value


def rows(qs, wanted: Iterable[str] = ()) -> Iterator[list]:
    """One CSV row per permit that fits `wanted` lead types (all permits if none given)."""
    wanted = set(wanted)
    for p in qs.select_related("contractor").order_by("-status_date", "-opened_date", "record_id").iterator():
        tags = targets_for(p.record_type, p.description, p.name)
        if wanted and not wanted.intersection(tags):
            continue
        c = p.contractor
        yield [
            safe_cell(v)
            for v in (
                "; ".join(TARGETS[t][0] for t in tags),
                p.jurisdiction,
                p.status_date or p.opened_date or "",
                p.record_id,
                p.record_type,
                p.status,
                p.address,
                c.name if c else "",
                c.phone if c else "",
                c.license_number if c else "",
                p.job_value if p.job_value is not None else "",
                p.description[:300],
                p.url,
            )
        ]
