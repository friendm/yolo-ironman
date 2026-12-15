import logging

import sentry_sdk
from django.conf import settings
from django.core.mail import mail_admins
from django.core.management.base import BaseCommand

from records.health import NEVER, check_all

log = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Check every daily source for failures, silence and sudden drops; alert on problems."

    def handle(self, *args, **opts):
        results = check_all()
        problems = [h for h in results if not h.ok and h.status != NEVER]
        for h in results:
            self.stdout.write(f"{h.source:40} {h.status:8} {h.week:6} this week  {h.detail}")
        for h in problems:
            # One Sentry issue per source and kind of problem, so a still-broken source doesn't page daily
            # as a new issue, and a fixed one resolves on its own.
            with sentry_sdk.new_scope() as scope:
                scope.fingerprint = ["source-health", h.source, h.status]
                scope.set_tag("source", h.source)
                sentry_sdk.capture_message(f"Source {h.source} is {h.status}: {h.detail}", level="warning")
            log.warning("source %s is %s: %s", h.source, h.status, h.detail)
        if problems and settings.ADMINS:
            lines = [f"{h.source}: {h.status}. {h.detail}" for h in problems]
            mail_admins(f"{len(problems)} permit source(s) need a look", "\n".join(lines), fail_silently=True)
        self.stdout.write(f"{len(problems)} problem(s) across {len(results)} sources.")
