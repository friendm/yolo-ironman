from base64 import b32encode

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django_otp.plugins.otp_static.models import StaticDevice, StaticToken
from django_otp.plugins.otp_totp.models import TOTPDevice

from accounts.models import User

BACKUP_CODES = 10


class Command(BaseCommand):
    help = (
        "Give a staff member an authenticator-app key and backup codes for signing in to the admin. "
        "Replaces any they had."
    )

    def add_arguments(self, parser):
        parser.add_argument("email")

    @transaction.atomic
    def handle(self, *args, email, **opts):
        user = User.objects.filter(email__iexact=email).first()
        if not user:
            raise CommandError(f"No user with email {email}")
        if not user.is_staff:
            raise CommandError(f"{email} is not staff; only staff can use the admin")

        TOTPDevice.objects.filter(user=user).delete()
        StaticDevice.objects.filter(user=user).delete()
        totp = TOTPDevice.objects.create(user=user, name="Authenticator app", confirmed=True)
        backup = StaticDevice.objects.create(user=user, name="Backup codes", confirmed=True)
        codes = [StaticToken.random_token() for _ in range(BACKUP_CODES)]
        StaticToken.objects.bulk_create(StaticToken(device=backup, token=c) for c in codes)

        b32 = b32encode(totp.bin_key).decode().rstrip("=")
        self.stdout.write(f"Authenticator for {user.email}\n")
        self.stdout.write("Add it to an authenticator app (1Password, Google Authenticator, Authy...):")
        self.stdout.write(f"  Setup key: {' '.join(b32[i : i + 4] for i in range(0, len(b32), 4))}")
        self.stdout.write(f"  Or open this link on the phone: {totp.config_url}\n")
        self.stdout.write("Backup codes (each works once; store them somewhere safe):")
        for code in codes:
            self.stdout.write(f"  {code}")
        self.stdout.write(f"\nSign in at {settings.SITE_URL}/{settings.ADMIN_URL}")
