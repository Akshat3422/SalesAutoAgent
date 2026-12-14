import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def assign_existing_campaigns(apps, schema_editor):
    """Campaigns created before accounts existed go to the first admin user, if there is one."""
    Campaign = apps.get_model("campaigns", "Campaign")
    User = apps.get_model(*settings.AUTH_USER_MODEL.split("."))
    owner = User.objects.filter(is_superuser=True).order_by("id").first()
    if owner:
        Campaign.objects.filter(user__isnull=True).update(user=owner)


class Migration(migrations.Migration):

    dependencies = [
        ("campaigns", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="campaign",
            name="user",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="campaigns",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.RunPython(assign_existing_campaigns, migrations.RunPython.noop),
        migrations.AlterUniqueTogether(
            name="campaign",
            unique_together={("user", "name", "is_deleted")},
        ),
    ]
