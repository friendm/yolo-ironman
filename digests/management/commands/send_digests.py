from django.core.management.base import BaseCommand, CommandError

from digests.digest import send_due


class Command(BaseCommand):
    help = "Email new permits to every subscriber whose digest is due."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Count what would be sent without sending.")

    def handle(self, *args, **opts):
        stats = send_due(dry_run=opts["dry_run"])
        self.stdout.write(", ".join(f"{k}: {v}" for k, v in stats.items()))
        if stats["failed"]:
            raise CommandError(f"{stats['failed']} digest(s) failed to send")
