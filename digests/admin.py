from django.contrib import admin

from .models import DigestPreference


@admin.register(DigestPreference)
class DigestPreferenceAdmin(admin.ModelAdmin):
    list_display = ("user", "is_enabled", "frequency", "jurisdictions", "targets", "keywords", "last_sent_at")
    list_filter = ("is_enabled", "frequency")
    search_fields = ("user__email",)
