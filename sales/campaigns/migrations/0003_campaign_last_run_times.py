from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("campaigns", "0002_campaign_user"),
    ]

    operations = [
        migrations.AddField(
            model_name="campaign",
            name="last_run_started_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="campaign",
            name="last_run_finished_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
