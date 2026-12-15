from django.conf import settings
from django.contrib import admin
from django.http import HttpResponse
from django.urls import include, path
from django.views.generic import RedirectView, TemplateView
from django_otp.admin import OTPAdminSite

from accounts.admin_login import AdminLoginForm
from records import badges, public

if settings.ADMIN_REQUIRE_2FA:
    # The admin sign-in form then also asks for a code from the staff member's authenticator app.
    admin.site.__class__ = OTPAdminSite
    admin.site.login_form = AdminLoginForm
    admin.site.login_template = "admin/login_2fa.html"
admin.site.site_header = f"{settings.SITE_NAME} admin"
admin.site.site_title = f"{settings.SITE_NAME} admin"

urlpatterns = [
    path("", TemplateView.as_view(template_name="home.html"), name="home"),
    path("healthz", lambda request: HttpResponse("ok", content_type="text/plain"), name="healthz"),
    path(settings.ADMIN_URL, admin.site.urls),
    path("", include("accounts.urls")),
    # allauth's own sign-in page would offer only the social buttons; ours has both.
    path("accounts/login/", RedirectView.as_view(pattern_name="login", query_string=True)),
    path("accounts/", include("allauth.urls")),  # social sign-in only (SOCIALACCOUNT_ONLY)
    path("billing/", include("billing.urls")),
    path("digest/", include("digests.urls")),
    path("permits/", include("records.urls")),
    path("contractors/", include("records.contractor_urls")),
    path("reports/", include("records.report_urls")),
    path("leaderboards/", include("records.leaderboard_urls")),
    path("badges/<int:pk>.png", badges.badge_image, name="badge_image"),
    path("", include("sponsors.urls")),
    path("", include("marketing.urls")),
    path("sitemap.xml", public.sitemap, name="sitemap"),
    path("robots.txt", public.robots, name="robots"),
]
