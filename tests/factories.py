from datetime import date

from accounts.models import User
from billing.models import Subscription
from digests.models import DigestPreference
from records.models import Permit


def user(email="pat@example.com", password="correct-horse-battery", active=True, **pref):
    u = User.objects.create_user(email=email, password=password)
    pref.setdefault("jurisdictions", ["City of Atlanta"])  # the default area of factories.permit
    DigestPreference.objects.create(user=u, **pref)
    if active is not None:
        Subscription.objects.create(user=u, stripe_customer_id=f"cus_{u.pk}", status="active" if active else "canceled")
    return u


def permit(record_id="BB-1", jurisdiction="City of Atlanta", **kw):
    defaults = dict(source="atlanta_accela", record_type="Commercial Alteration", opened_date=date.today())
    return Permit.objects.create(record_id=record_id, jurisdiction=jurisdiction, **{**defaults, **kw})


def next_monday(now=None):
    """The next Monday morning run (today's, if today is Monday): when weekly (free) digests go out."""
    from datetime import timedelta

    from django.utils import timezone

    now = timezone.localtime(now or timezone.now())
    return now + timedelta(days=(7 - now.weekday()) % 7)
