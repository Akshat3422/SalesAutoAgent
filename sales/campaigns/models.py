from django.conf import settings
from django.db import models


class Campaign(models.Model):
    # Primary key: the automatic "id" column. Each campaign belongs to one user;
    # a user can have many campaigns (user.campaigns.all()).
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="campaigns",
        # Only campaigns created before accounts existed can be empty; new ones always have a user
        null=True,
        blank=True,
    )
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, null=True)
    total_companies_found = models.PositiveIntegerField(default=0)
    email_extracted = models.PositiveIntegerField(default=0)
    total_email_send = models.PositiveIntegerField(default=0)
    total_companies = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    is_active = models.BooleanField(default=True)
    is_deleted = models.BooleanField(default=False)
    # Timing of the latest pipeline run, used to estimate queue waiting times
    last_run_started_at = models.DateTimeField(blank=True, null=True)
    last_run_finished_at = models.DateTimeField(blank=True, null=True)

    def __str__(self):
        return self.name

    class Meta:
        ordering = ["-created_at"]
        # Names only need to be unique per user
        unique_together = ("user", "name", "is_deleted")
