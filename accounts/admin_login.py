"""Admin sign-in with one code field that takes either an authenticator code or a backup code."""

from __future__ import annotations

import re

from django import forms
from django_otp.admin import OTPAdminAuthenticationForm
from django_otp.plugins.otp_static.models import StaticDevice
from django_otp.plugins.otp_totp.models import TOTPDevice

SIX_DIGITS = re.compile(r"^\d{6}$")


class AdminLoginForm(OTPAdminAuthenticationForm):
    """django-otp needs to be told which device a code is for (it no longer tries each one, which would
    count failures against devices that weren't used). Pick it from the code's shape: six digits come
    from the authenticator app; anything else is a backup code."""

    otp_device = forms.CharField(required=False, widget=forms.HiddenInput)

    def _chosen_device(self, user):
        token = (self.cleaned_data.get("otp_token") or "").strip().replace(" ", "")
        self.cleaned_data["otp_token"] = token
        model = TOTPDevice if SIX_DIGITS.match(token) else StaticDevice
        return model.objects.devices_for_user(user, confirmed=True).first()

    def _update_form(self, user):
        # The parent fills a device <select>; this form has none.
        pass
