from django.conf import settings
from django.db import models

ACTIVE_STATUSES = {"active", "trialing"}


class Subscription(models.Model):
    """A user's Stripe customer and subscription, kept in step with Stripe by the webhook."""

    ONE_METRO = "metro"
    ALL_METROS = "all"
    TIERS = [(ONE_METRO, "One metro"), (ALL_METROS, "All metros")]

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="subscription")
    stripe_customer_id = models.CharField(max_length=255, unique=True)
    stripe_subscription_id = models.CharField(max_length=255, blank=True, db_index=True)
    # Stripe's subscription status: incomplete, trialing, active, past_due, canceled, unpaid, ...
    status = models.CharField(max_length=32, default="incomplete")
    current_period_end = models.DateTimeField(null=True, blank=True)
    cancel_at_period_end = models.BooleanField(default=False)
    # When the subscription first became active (the Pro conversion time for ad reporting).
    started_at = models.DateTimeField(null=True, blank=True)
    # Which Pro price the subscription is on (from its Stripe price); the metro itself is on the user.
    tier = models.CharField(max_length=10, choices=TIERS, default=ONE_METRO)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user} ({self.status})"

    @property
    def is_active(self) -> bool:
        return self.status in ACTIVE_STATUSES
