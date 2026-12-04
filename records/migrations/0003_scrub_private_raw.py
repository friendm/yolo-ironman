"""Remove owners', applicants' and permit holders' personal details from permits already stored.

New records are scrubbed at ingest (permits.privacy.scrub); this applies the same rule to old ones.
"""

from django.db import migrations

BATCH = 1000


def scrub_existing(apps, schema_editor):
    from permits.privacy import scrub

    Permit = apps.get_model("records", "Permit")
    changed = []
    for permit in Permit.objects.only("id", "raw").iterator(chunk_size=BATCH):
        clean = scrub(permit.raw)
        if clean != permit.raw:
            permit.raw = clean
            changed.append(permit)
        if len(changed) >= BATCH:
            Permit.objects.bulk_update(changed, ["raw"])
            changed = []
    if changed:
        Permit.objects.bulk_update(changed, ["raw"])


class Migration(migrations.Migration):
    dependencies = [("records", "0002_contractors")]
    operations = [migrations.RunPython(scrub_existing, migrations.RunPython.noop)]
