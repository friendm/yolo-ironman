from django.db import models


class Permit(models.Model):
    """One building permit, merged across sources that report the same record."""

    jurisdiction = models.CharField(max_length=100, db_index=True)
    record_id = models.CharField(max_length=100)
    source = models.CharField(max_length=50, help_text="The source that last updated this record.")
    record_type = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=200, blank=True)
    opened_date = models.DateField(null=True, blank=True, db_index=True)
    status_date = models.DateField(null=True, blank=True)
    address = models.CharField(max_length=500, blank=True)
    name = models.CharField(max_length=500, blank=True)
    description = models.TextField(blank=True)
    job_value = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    parcel = models.CharField(max_length=100, blank=True)
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    url = models.URLField(max_length=1000, blank=True)
    raw = models.JSONField(default=dict, blank=True)
    first_seen_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["jurisdiction", "record_id"], name="unique_permit")]
        ordering = ["-opened_date", "-record_id"]

    def __str__(self):
        return f"{self.record_id} ({self.jurisdiction})"


class IngestRun(models.Model):
    source = models.CharField(max_length=50)
    since = models.DateField()
    until = models.DateField()
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    fetched = models.PositiveIntegerField(default=0)
    created = models.PositiveIntegerField(default=0)
    error = models.TextField(blank=True)

    class Meta:
        ordering = ["-started_at"]

    def __str__(self):
        return f"{self.source} {self.since}..{self.until}"
