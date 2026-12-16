from django.contrib import admin

from .models import Link, Page


class LinkInline(admin.TabularInline):
    model = Link
    extra = 0
    readonly_fields = ("clicks",)


@admin.register(Page)
class PageAdmin(admin.ModelAdmin):
    list_display = ("handle", "name", "trade", "owner", "is_live", "is_disabled", "views", "created_at")
    list_filter = ("is_live", "is_disabled", "theme")
    search_fields = ("handle", "name", "owner__email")
    readonly_fields = ("views", "created_at", "updated_at")
    raw_id_fields = ("owner",)
    inlines = [LinkInline]
    actions = ["disable", "enable"]

    @admin.action(description="Hide selected pages (abuse)")
    def disable(self, request, queryset):
        queryset.update(is_disabled=True)

    @admin.action(description="Un-hide selected pages")
    def enable(self, request, queryset):
        queryset.update(is_disabled=False)
