"""Pro subscriptions that started from a Google Ads click, as a Google Ads offline-conversion CSV.

    python manage.py export_ad_conversions --days 30 -o pro-conversions.csv

Upload it in Google Ads: Goals > Conversions > Uploads. The conversion name must match an "Import"
conversion action (GOOGLE_ADS_PRO_CONVERSION_NAME, default "Pro subscription"). Google accepts clicks
up to 90 days old and drops rows it has already seen.
"""

from __future__ import annotations

import contextlib
import csv
import sys
from datetime import datetime, timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from billing.models import Subscription

HEADER = ["Google Click ID", "Conversion Name", "Conversion Time", "Conversion Value", "Conversion Currency"]
MAX_CLICK_AGE = timedelta(days=90)


class Command(BaseCommand):
    help = "Export Pro conversions with their Google Ads click IDs for offline-conversion upload."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=30, help="Subscriptions that started in the last N days.")
        parser.add_argument("-o", "--output", help="CSV file (default: standard output).")

    def handle(self, *args, **opts):
        now = timezone.now()
        # Started in the window; one cancelled since still converted, so status isn't filtered.
        subs = Subscription.objects.filter(started_at__gte=now - timedelta(days=opts["days"])).select_related("user")
        target = open(opts["output"], "w", newline="") if opts["output"] else contextlib.nullcontext(sys.stdout)  # noqa: SIM115
        count = 0
        with target as out:
            writer = csv.writer(out)
            writer.writerow(HEADER)
            for sub in subs:
                data = sub.user.attribution or {}
                gclid = data.get("gclid")
                if not gclid:
                    continue
                clicked = datetime.fromisoformat(data["click_at"]) if data.get("click_at") else None
                if clicked and now - clicked > MAX_CLICK_AGE:
                    continue
                converted = sub.started_at
                all_metros = sub.tier == sub.ALL_METROS
                value = settings.PRO_ALL_CONVERSION_VALUE if all_metros else settings.PRO_CONVERSION_VALUE
                writer.writerow(
                    [
                        gclid,
                        settings.GOOGLE_ADS_PRO_CONVERSION_NAME,
                        timezone.localtime(converted).strftime("%Y-%m-%d %H:%M:%S%z"),
                        f"{value:.2f}",
                        "USD",
                    ]
                )
                count += 1
        if opts["output"]:
            self.stderr.write(f"{count} conversions -> {opts['output']}")
