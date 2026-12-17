"""Check that uploads reach the bucket: write a tiny test file, read it back, delete it.

Run it in the Railway console of the web service after adding the bucket variables:
    python manage.py check_bucket
"""

import uuid

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Write, read and delete a test file in upload storage (the bucket) to check it's set up."

    def handle(self, *args, **options):
        backend = f"{type(default_storage).__module__}.{type(default_storage).__name__}"
        if not settings.BUCKET_NAME:
            self.stdout.write(
                self.style.WARNING(
                    "No bucket configured: uploads go to the local disk, which Railway wipes on every deploy.\n"
                    "Add the bucket's variables to this service (see tradesbio/README.md: License photos)."
                )
            )
        else:
            options = settings.STORAGES["default"]["OPTIONS"]
            self.stdout.write(f"Bucket: {settings.BUCKET_NAME}  endpoint: {options['endpoint_url'] or 'AWS default'}")
        self.stdout.write(f"Storage: {backend}")
        name = f"healthchecks/{uuid.uuid4().hex}.txt"
        body = b"tradesbio bucket check"
        try:
            saved = default_storage.save(name, ContentFile(body))
            with default_storage.open(saved) as f:
                read = f.read()
            default_storage.delete(saved)
        except Exception as exc:  # show the provider's reason (wrong key, bucket name, endpoint...)
            raise CommandError(f"Bucket check failed: {type(exc).__name__}: {exc}") from exc
        if read != body:
            raise CommandError("Bucket check failed: the file read back didn't match what was written.")
        self.stdout.write(
            self.style.SUCCESS("OK: wrote, read back and deleted a test file. License photo uploads will work.")
        )
