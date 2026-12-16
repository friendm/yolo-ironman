import re

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection


class Command(BaseCommand):
    help = "Create this app's Postgres schema if it doesn't exist (run before migrate). No-op on SQLite."

    def handle(self, *args, **options):
        if connection.vendor != "postgresql":
            return
        schema = settings.DB_SCHEMA
        if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", schema):
            raise CommandError(f"DB_SCHEMA must be a plain lowercase name, not {schema!r}")
        with connection.cursor() as cursor:
            cursor.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')
        self.stdout.write(f"schema {schema} ready")
