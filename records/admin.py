from django.contrib import admin
from django.template.response import TemplateResponse
from django.urls import path

from . import health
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
    change_list_template = "admin/records/ingestrun/change_list.html"

    def get_urls(self):
        view = self.admin_site.admin_view(self.health_view)
        return [path("health/", view, name="records_source_health"), *super().get_urls()]

    def health_view(self, request):
        results = sorted(health.check_all(), key=lambda h: (h.ok, h.status == health.NEVER, h.source))
        context = {
            **self.admin_site.each_context(request),
            "title": "Source health",
            "opts": self.model._meta,
            "results": results,
            "problems": sum(1 for h in results if not h.ok and h.status != health.NEVER),
        }
        return TemplateResponse(request, "admin/records/health.html", context)
