"""Export permits for one or more targets as CSV, for outreach lists and samples.

python manage.py export_leads --target new_homes --area "City of Atlanta, GA" --days 30 -o atlanta-new-homes.csv
"""

from __future__ import annotations

import contextlib
import csv
import sys

from django.core.management.base import BaseCommand, CommandError

from permits.leads import TARGETS
from records.exports import COLUMNS, recent, rows


class Command(BaseCommand):
    help = "Export permits matching targets (see permits.leads.TARGETS) as CSV."

    def add_arguments(self, parser):
        parser.add_argument("--target", action="append", choices=sorted(TARGETS), help="Repeat for several.")
        parser.add_argument("--area", action="append", help="Jurisdiction, e.g. 'City of Atlanta, GA'. Repeatable.")
        parser.add_argument("--state", help="Two-letter state, e.g. GA (all its areas).")
        parser.add_argument("--days", type=int, default=30, help="Permits opened or issued in the last N days.")
        parser.add_argument("-o", "--output", help="CSV file (default: standard output).")

    def handle(self, *args, **opts):
        qs = recent(opts["days"])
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
        for row in rows(qs, wanted):
            writer.writerow(row)
            count += 1
        return count
