from django.contrib import admin

from .models import Contractor, IngestRun, Permit


@admin.register(Permit)
class PermitAdmin(admin.ModelAdmin):
    list_display = (
        "record_id",
        "jurisdiction",
        "record_type",
        "status",
        "opened_date",
        "address",
        "contractor",
        "source",
    )
    list_filter = ("jurisdiction", "source", "opened_date")
    search_fields = ("record_id", "address", "name", "description")
    date_hierarchy = "opened_date"
    readonly_fields = ("first_seen_at", "updated_at")
    raw_id_fields = ("contractor",)


@admin.register(Contractor)
class ContractorAdmin(admin.ModelAdmin):
    list_display = ("name", "state", "permit_count", "last_permit_date", "phone", "license_number")
    list_filter = ("state",)
    search_fields = ("name", "match_key", "phone", "license_number")
    readonly_fields = ("match_key", "first_seen_at", "permit_count", "enrichment", "enriched_at")


@admin.register(IngestRun)
class IngestRunAdmin(admin.ModelAdmin):
    list_display = ("source", "since", "until", "started_at", "finished_at", "fetched", "created", "error")
    list_filter = ("source",)
