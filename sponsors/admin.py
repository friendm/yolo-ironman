from django.contrib import admin
from django.utils.html import format_html

from .models import Sponsor, SponsorDay
from .placement import report_url


class SponsorDayInline(admin.TabularInline):
    model = SponsorDay
    extra = 0
    readonly_fields = ("day", "impressions", "clicks")
    can_delete = False


@admin.register(Sponsor)
class SponsorAdmin(admin.ModelAdmin):
    list_display = ("company", "headline", "status", "starts_on", "ends_on", "shown", "clicked", "paid_at")
    list_filter = ("status",)
    search_fields = ("company", "headline", "contact_email")
    readonly_fields = ("created_at", "paid_at", "stripe_session_id", "report_link")
    inlines = [SponsorDayInline]
    actions = ["approve", "pause"]

    @admin.display(description="Emails")
    def shown(self, obj):
        return obj.totals()["impressions"]

    @admin.display(description="Clicks")
    def clicked(self, obj):
        return obj.totals()["clicks"]

    @admin.display(description="Sponsor's report")
    def report_link(self, obj):
        return format_html('<a href="{0}">{0}</a>', report_url(obj)) if obj.pk else "-"

    @admin.action(description="Approve selected sponsors")
    def approve(self, request, queryset):
        queryset.update(status=Sponsor.APPROVED)

    @admin.action(description="Pause selected sponsors")
    def pause(self, request, queryset):
        queryset.update(status=Sponsor.PAUSED)
