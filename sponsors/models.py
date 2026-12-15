"""Sponsor messages in free digests: who, what, where, when, and how they did."""

from __future__ import annotations

from django.db import models
from django.db.models import F


class Sponsor(models.Model):
    PENDING = "pending"
    APPROVED = "approved"
    PAUSED = "paused"
    REJECTED = "rejected"
    STATUSES = [(PENDING, "Pending review"), (APPROVED, "Approved"), (PAUSED, "Paused"), (REJECTED, "Rejected")]

    company = models.CharField(max_length=200)
    contact_email = models.EmailField()
    headline = models.CharField(max_length=80)
    body = models.CharField(max_length=240, help_text="One or two sentences.")
    link_url = models.URLField(max_length=500)
    link_text = models.CharField(max_length=40, default="Learn more")
    # A logo or product photo, cleaned by sponsors.images.clean (stored under a random name).
    image = models.ImageField(upload_to="sponsors/", blank=True)
    # Empty means everywhere / every lead type.
    areas = models.JSONField(default=list, blank=True, help_text="Jurisdictions; empty means all.")
    targets = models.JSONField(default=list, blank=True, help_text="Lead types (TARGETS keys); empty means all.")
    starts_on = models.DateField()
    ends_on = models.DateField()
    status = models.CharField(max_length=10, choices=STATUSES, default=PENDING)
    # Self-serve purchases (the Advertise page).
    price_cents = models.PositiveIntegerField(default=0)
    stripe_session_id = models.CharField(max_length=255, blank=True, db_index=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-starts_on", "company"]

    def __str__(self):
        return f"{self.company}: {self.headline}"

    @classmethod
    def running(cls, day):
        return cls.objects.filter(status=cls.APPROVED, starts_on__lte=day, ends_on__gte=day)

    def fits(self, areas, targets) -> bool:
        area_ok = not self.areas or bool(set(self.areas) & set(areas))
        target_ok = not self.targets or bool(set(self.targets) & set(targets))
        return area_ok and target_ok

    @property
    def image_url(self) -> str | None:
        from .images import url

        return url(self)

    def totals(self) -> dict[str, int]:
        agg = self.days.aggregate(impressions=models.Sum("impressions"), clicks=models.Sum("clicks"))
        return {k: v or 0 for k, v in agg.items()}


class SponsorDay(models.Model):
    """Emails carrying the sponsor and clicks on its link, per day."""

    sponsor = models.ForeignKey(Sponsor, on_delete=models.CASCADE, related_name="days")
    day = models.DateField()
    impressions = models.PositiveIntegerField(default=0)
    clicks = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["sponsor", "day"], name="unique_sponsor_day")]
        ordering = ["-day"]

    @classmethod
    def bump(cls, sponsor: Sponsor, day, field: str) -> None:
        row, _ = cls.objects.get_or_create(sponsor=sponsor, day=day)
        cls.objects.filter(pk=row.pk).update(**{field: F(field) + 1})
