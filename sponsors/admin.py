from django import forms
from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html

from . import images
from .models import Sponsor, SponsorDay
from .placement import report_url


class SponsorDayInline(admin.TabularInline):
    model = SponsorDay
    extra = 0
    readonly_fields = ("day", "impressions", "clicks")
    can_delete = False


class SponsorAdminForm(forms.ModelForm):
    link_url = forms.URLField(max_length=500, assume_scheme="https", widget=forms.TextInput(attrs={"size": 60}))

    class Meta:
        model = Sponsor
        fields = "__all__"

    def clean_image(self):
        image = self.cleaned_data.get("image")
        # A new upload goes through the same checks and clean-up as the Advertise page's.
        if image and image is not self.instance.image and hasattr(image, "content_type"):
            return images.clean(image)
        return image


@admin.register(Sponsor)
class SponsorAdmin(admin.ModelAdmin):
    form = SponsorAdminForm
    list_display = ("company", "headline", "status", "starts_on", "ends_on", "shown", "clicked", "paid_at")
    list_filter = ("status",)
    search_fields = ("company", "headline", "contact_email")
    readonly_fields = ("image_preview", "email_preview", "created_at", "paid_at", "stripe_session_id", "report_link")
    inlines = [SponsorDayInline]
    actions = ["approve", "pause", "send_test"]

    @admin.display(description="Image as uploaded")
    def image_preview(self, obj):
        src = images.url(obj, absolute=False)
        return format_html('<img src="{}" alt="" width="160">', src) if src else "-"

    @admin.display(description="Preview")
    def email_preview(self, obj):
        if not obj.pk:
            return "-"
        url = reverse("sponsors:email_preview", args=[obj.pk])
        return format_html('<a href="{}" target="_blank" rel="noopener">Open in a sample digest</a>', url)

    @admin.action(description="Email me a test digest with this ad")
    def send_test(self, request, queryset):
        from django.core.mail import EmailMultiAlternatives

        from .views import sample_digest_html

        for sponsor in queryset[:5]:
            msg = EmailMultiAlternatives(
                subject=f"[Test] {sponsor.company}: {sponsor.headline}",
                body=f"{sponsor.headline}\n{sponsor.body}\n{sponsor.link_text}: {sponsor.link_url}\n",
                to=[request.user.email],
            )
            msg.attach_alternative(sample_digest_html(sponsor), "text/html")
            msg.send()
        self.message_user(
            request, f"Sent a test digest to {request.user.email}. Check it in Gmail, Outlook and on a phone."
        )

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
