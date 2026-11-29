from django.contrib import admin

from .models import IngestRun, Permit


@admin.register(Permit)
class PermitAdmin(admin.ModelAdmin):
    list_display = ("record_id", "jurisdiction", "record_type", "status", "opened_date", "address", "source")
    list_filter = ("jurisdiction", "source", "opened_date")
    search_fields = ("record_id", "address", "name", "description")
    date_hierarchy = "opened_date"
    readonly_fields = ("first_seen_at", "updated_at")


@admin.register(IngestRun)
class IngestRunAdmin(admin.ModelAdmin):
    list_display = ("source", "since", "until", "started_at", "finished_at", "fetched", "created", "error")
    list_filter = ("source",)
