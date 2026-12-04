from django.conf import settings
from django.core.checks import Warning, register


@register()
def mailing_address(app_configs, **kwargs):
    if settings.DEBUG or settings.MAILING_ADDRESS:
        return []
    return [
        Warning(
            "MAILING_ADDRESS is not set.",
            hint="Commercial email must carry a valid postal address (CAN-SPAM); digests print it in the footer.",
            id="digests.W001",
        )
    ]
