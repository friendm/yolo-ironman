"""Write a personalized first email for each new prospect, for an outreach tool's CSV import.

    python manage.py export_outreach -o outreach.csv [--status new] [--area "City of Atlanta, GA"] [--mark-contacted]

Each row has the prospect's email, first name and company, a subject and body with real counts and three
example permits from their area, and their private sample-page link. Prospects without an email, or with
no matching permits in the last 14 days, are left out. Send from a separate domain, not your digest one.
"""

from __future__ import annotations

import csv

from django.core.management.base import BaseCommand
from django.utils import timezone

from marketing.models import Prospect
from marketing.outreach import email_for, sample_url
from records.exports import safe_cell


class Command(BaseCommand):
    help = "Export personalized outreach emails as CSV."

    def add_arguments(self, parser):
        parser.add_argument("-o", "--output", required=True)
        parser.add_argument("--status", default=Prospect.NEW)
        parser.add_argument("--area")
        parser.add_argument("--mark-contacted", action="store_true", help="Mark exported prospects contacted.")

    def handle(self, *args, **opts):
        qs = Prospect.objects.filter(status=opts["status"]).exclude(email="")
        if opts["area"]:
            qs = qs.filter(area=opts["area"])
        written, empty = [], 0
        with open(opts["output"], "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["email", "first_name", "company", "subject", "body", "sample_url"])
            for p in qs:
                mail = email_for(p)
                if mail["total"] == "0":
                    empty += 1
                    continue
                first = (p.contact_name or "").split(" ")[0]
                w.writerow(
                    [safe_cell(v) for v in (p.email, first, p.company, mail["subject"], mail["body"], sample_url(p))]
                )
                written.append(p.pk)
        if opts["mark_contacted"] and written:
            Prospect.objects.filter(pk__in=written).update(status=Prospect.CONTACTED, contacted_at=timezone.now())
        self.stdout.write(f"{len(written)} emails -> {opts['output']} ({empty} prospects had no recent permits)")
