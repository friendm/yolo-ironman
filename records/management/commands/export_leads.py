"""Export permits for one or more targets as CSV, for outreach lists and samples.

python manage.py export_leads --target new_homes --area "City of Atlanta, GA" --days 30 -o atlanta-new-homes.csv
"""

from __future__ import annotations

import contextlib
import csv
import sys
from datetime import date, timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q

from permits.leads import TARGETS, targets_for
from records.models import Permit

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


class Command(BaseCommand):
    help = "Export permits matching targets (see permits.leads.TARGETS) as CSV."

    def add_arguments(self, parser):
        parser.add_argument("--target", action="append", choices=sorted(TARGETS), help="Repeat for several.")
        parser.add_argument("--area", action="append", help="Jurisdiction, e.g. 'City of Atlanta, GA'. Repeatable.")
        parser.add_argument("--state", help="Two-letter state, e.g. GA (all its areas).")
        parser.add_argument("--days", type=int, default=30, help="Permits opened or issued in the last N days.")
        parser.add_argument("-o", "--output", help="CSV file (default: standard output).")

    def handle(self, *args, **opts):
        cutoff = date.today() - timedelta(days=opts["days"])
        qs = Permit.objects.filter(Q(opened_date__gte=cutoff) | Q(status_date__gte=cutoff))
        if opts["area"]:
            qs = qs.filter(jurisdiction__in=opts["area"])
        if opts["state"]:
            qs = qs.filter(jurisdiction__endswith=f", {opts['state'].upper()}")
        if not (opts["area"] or opts["state"]):
            raise CommandError("Give --area or --state.")
        wanted = set(opts["target"] or ())
        target = open(opts["output"], "w", newline="") if opts["output"] else contextlib.nullcontext(sys.stdout)  # noqa: SIM115
        with target as out:
            count = self._write(csv.writer(out), qs, wanted)
        if opts["output"]:
            self.stderr.write(f"{count} permits -> {opts['output']}")

    def _write(self, writer, qs, wanted: set[str]) -> int:
        writer.writerow(COLUMNS)
        count = 0
        for p in qs.select_related("contractor").order_by("-status_date", "-opened_date").iterator():
            tags = targets_for(p.record_type, p.description, p.name)
            if wanted and not wanted.intersection(tags):
                continue
            c = p.contractor
            writer.writerow(
                [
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
                ]
            )
            count += 1
        return count
