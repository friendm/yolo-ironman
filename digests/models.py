from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone

# The areas a subscriber can pick: jurisdictions with a current (not historical or blocked) source.
JURISDICTIONS = [
    ("City of Atlanta", "City of Atlanta"),
    ("Gwinnett County (unincorporated)", "Gwinnett County (unincorporated)"),
    ("Alpharetta", "Alpharetta"),
    ("Johns Creek", "Johns Creek"),
    ("DeKalb County (unincorporated)", "DeKalb County (unincorporated)"),
]


class DigestPreference(models.Model):
    DAILY = "daily"
    WEEKLY = "weekly"
    FREQUENCIES = [(DAILY, "Daily"), (WEEKLY, "Weekly (Mondays)")]
    # A run a few hours early still counts as due, so a cron that drifts doesn't skip a day.
    INTERVALS = {DAILY: timedelta(hours=20), WEEKLY: timedelta(days=6, hours=20)}

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="digest")
    jurisdictions = models.JSONField(default=list, blank=True, help_text="Empty means every area.")
    frequency = models.CharField(max_length=10, choices=FREQUENCIES, default=DAILY)
    keywords = models.CharField(
        max_length=300,
        blank=True,
        help_text="Comma-separated. Only permits whose type, name or description contains one of these.",
    )
    is_enabled = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_sent_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.user} ({self.frequency})"

    @property
    def keyword_list(self) -> list[str]:
        return [k.strip() for k in self.keywords.split(",") if k.strip()]

    def is_due(self, now) -> bool:
        if self.frequency == self.WEEKLY and timezone.localtime(now).weekday() != 0 and self.last_sent_at:
            return False
        return self.last_sent_at is None or now - self.last_sent_at >= self.INTERVALS[self.frequency]
