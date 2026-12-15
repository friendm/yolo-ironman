from django.conf import settings
from django.db import models


class Prospect(models.Model):
    """A business to contact (a dumpster company, a supply house ...), with its personal sample page."""

    NEW = "new"
    CONTACTED = "contacted"
    VIEWED = "viewed"
    SIGNED_UP = "signed_up"
    NOT_INTERESTED = "not_interested"
    STATUSES = [
        (NEW, "New"),
        (CONTACTED, "Contacted"),
        (VIEWED, "Viewed sample"),
        (SIGNED_UP, "Signed up"),
        (NOT_INTERESTED, "Not interested"),
    ]

    company = models.CharField(max_length=200)
    contact_name = models.CharField(max_length=200, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    website = models.URLField(blank=True)
    area = models.CharField(max_length=100, help_text="Jurisdiction, e.g. 'City of Atlanta, GA'.")
    targets = models.JSONField(default=list, blank=True, help_text="Lead types (TARGETS keys) to show them.")
    source = models.CharField(max_length=100, blank=True, help_text="Where the prospect came from.")
    notes = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUSES, default=NEW, db_index=True)
    sample_views = models.PositiveIntegerField(default=0)
    last_viewed_at = models.DateTimeField(null=True, blank=True)
    contacted_at = models.DateTimeField(null=True, blank=True)
    signed_up_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["status", "company"]

    def __str__(self):
        return f"{self.company} ({self.area})"
