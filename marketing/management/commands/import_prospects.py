"""Import prospects from a CSV.

    python manage.py import_prospects prospects.csv --source "google maps"

Columns (header row; only company and area are required): company, contact_name, email, phone, website,
area (e.g. "City of Atlanta, GA"), targets (lead types separated by ";", e.g. "job_site;demolition"),
notes. Rows whose email (or company and area) is already a prospect are skipped.
"""

from __future__ import annotations

import csv

from django.core.management.base import BaseCommand, CommandError

from marketing.models import Prospect
from permits.leads import TARGETS


class Command(BaseCommand):
    help = "Import prospects from a CSV file."

    def add_arguments(self, parser):
        parser.add_argument("path")
        parser.add_argument("--source", default="", help="Where these prospects came from.")

    def handle(self, *args, **opts):
        created = skipped = 0
        with open(opts["path"], newline="", encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh)
            missing = {"company", "area"} - set(reader.fieldnames or [])
            if missing:
                raise CommandError(f"Missing columns: {', '.join(sorted(missing))}")
            for i, row in enumerate(reader, start=2):
                row = {k.strip(): (v or "").strip() for k, v in row.items() if k}
                if not row.get("company") or not row.get("area"):
                    self.stderr.write(f"line {i}: needs company and area; skipped")
                    skipped += 1
                    continue
                targets = [t.strip() for t in row.get("targets", "").replace(",", ";").split(";") if t.strip()]
                unknown = [t for t in targets if t not in TARGETS]
                if unknown:
                    self.stderr.write(f"line {i}: unknown lead types {unknown}; skipped")
                    skipped += 1
                    continue
                email = row.get("email", "").lower()
                dupes = (
                    Prospect.objects.filter(email=email)
                    if email
                    else Prospect.objects.filter(company__iexact=row["company"], area=row["area"])
                )
                if dupes.exists():
                    skipped += 1
                    continue
                Prospect.objects.create(
                    company=row["company"],
                    contact_name=row.get("contact_name", ""),
                    email=email,
                    phone=row.get("phone", ""),
                    website=row.get("website", ""),
                    area=row["area"],
                    targets=targets,
                    notes=row.get("notes", ""),
                    source=opts["source"],
                )
                created += 1
        self.stdout.write(f"{created} prospects imported, {skipped} skipped")
