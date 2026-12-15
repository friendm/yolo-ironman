from django.db import models


class Contractor(models.Model):
    """A company named as the contractor on permits, one per (state, name key).

    Permits spell names many ways; `match_key` (permits.contractors.match_key) folds them together, so
    "ACME BUILDERS, LLC" and "Acme Builders Inc" are one row. Scoped by state: the same name in two
    states is usually two companies."""

    state = models.CharField(max_length=2, blank=True)
    match_key = models.CharField(max_length=300)
    name = models.CharField(max_length=300, help_text="The name as first reported.")
    phone = models.CharField(max_length=20, blank=True)
    license_number = models.CharField(max_length=100, blank=True)
    first_seen_at = models.DateTimeField(auto_now_add=True)
    last_permit_date = models.DateField(null=True, blank=True, db_index=True)
    permit_count = models.PositiveIntegerField(default=0, help_text="Permits linked to this contractor.")
    # Filled later by enrichment (website, company size, contacts); kept as-is from the provider.
    enrichment = models.JSONField(default=dict, blank=True)
    enriched_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["state", "match_key"], name="unique_contractor")]
        ordering = ["-permit_count", "name"]

    def __str__(self):
        return f"{self.name} ({self.state})" if self.state else self.name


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
    contractor = models.ForeignKey(Contractor, null=True, blank=True, on_delete=models.SET_NULL, related_name="permits")
    raw = models.JSONField(default=dict, blank=True)
    first_seen_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["jurisdiction", "record_id"], name="unique_permit")]
        ordering = ["-opened_date", "-record_id"]

    def __str__(self):
        return f"{self.record_id} ({self.jurisdiction})"

    @property
    def link(self) -> str:
        """The record's page at the source, only if it's an http(s) URL (never javascript: or data:)."""
        return self.url if self.url.lower().startswith(("http://", "https://")) else ""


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
