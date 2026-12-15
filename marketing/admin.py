from django.contrib import admin
from django.utils import timezone
from django.utils.html import format_html

from .models import Prospect
from .outreach import sample_url


@admin.register(Prospect)
class ProspectAdmin(admin.ModelAdmin):
    list_display = ("company", "area", "status", "sample_views", "last_viewed_at", "email", "source")
    list_filter = ("status", "area", "source")
    search_fields = ("company", "email", "contact_name", "notes")
    readonly_fields = ("sample_link", "sample_views", "last_viewed_at", "signed_up_user", "created_at")
    actions = ["mark_contacted", "mark_not_interested"]

    @admin.display(description="Sample page")
    def sample_link(self, obj):
        return format_html('<a href="{0}" target="_blank" rel="noopener">{0}</a>', sample_url(obj)) if obj.pk else "-"

    @admin.action(description="Mark contacted")
    def mark_contacted(self, request, queryset):
        queryset.filter(status=Prospect.NEW).update(status=Prospect.CONTACTED, contacted_at=timezone.now())

    @admin.action(description="Mark not interested")
    def mark_not_interested(self, request, queryset):
        queryset.update(status=Prospect.NOT_INTERESTED)
