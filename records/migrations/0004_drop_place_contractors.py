"""Remove contractor records whose 'name' was only a place ("GA, United States"), from a parsing bug in
Atlanta's permit pages. Their permits are unlinked, not deleted."""

from django.db import migrations


def drop(apps, schema_editor):
    from permits.contractors import display_name

    Contractor = apps.get_model("records", "Contractor")
    Permit = apps.get_model("records", "Permit")
    bad = [c.pk for c in Contractor.objects.only("id", "name").iterator() if display_name(c.name) is None]
    if bad:
        Permit.objects.filter(contractor_id__in=bad).update(contractor=None)
        Contractor.objects.filter(pk__in=bad).delete()


class Migration(migrations.Migration):
    dependencies = [("records", "0003_scrub_private_raw")]
    operations = [migrations.RunPython(drop, migrations.RunPython.noop)]
