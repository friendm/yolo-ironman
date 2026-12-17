from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("bio", "0001_initial")]

    operations = [
        # Pages made before the guided setup existed count as set up, so their owners aren't sent through it.
        migrations.AddField(
            model_name="page",
            name="setup_done",
            field=models.BooleanField(default=True, help_text="Finished the guided setup (bio/setup.py)."),
        ),
        migrations.AlterField(
            model_name="page",
            name="setup_done",
            field=models.BooleanField(default=False, help_text="Finished the guided setup (bio/setup.py)."),
        ),
    ]
