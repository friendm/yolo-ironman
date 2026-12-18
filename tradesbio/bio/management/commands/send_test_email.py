from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Send a test email right now and show the email settings, to check that sign-in emails can go out."

    def add_arguments(self, parser):
        parser.add_argument("address", help="Where to send the test email")

    def handle(self, *args, address, **options):
        self.stdout.write(f"Email backend: {settings.EMAIL_BACKEND}")
        self.stdout.write(f"From:          {settings.DEFAULT_FROM_EMAIL}")
        self.stdout.write(f"Links go to:   {settings.SITE_URL} (or whichever address people sign in at)")
        if settings.EMAIL_BACKEND.endswith("console.EmailBackend"):
            self.stdout.write(self.style.WARNING("RESEND_API_KEY isn't set: emails are only printed, not sent."))
        if "@localhost" in settings.DEFAULT_FROM_EMAIL:
            self.stdout.write(self.style.WARNING("DEFAULT_FROM_EMAIL isn't set: Resend will refuse this sender."))
        try:
            send_mail(
                f"{settings.SITE_NAME} test email",
                f"This is a test from {settings.SITE_NAME}. If you can read it, sign-in emails work.",
                None,
                [address],
            )
        except Exception as error:
            raise CommandError(f"Sending failed: {error}") from error
        self.stdout.write(self.style.SUCCESS(f"Sent to {address}."))
