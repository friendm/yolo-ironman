from django.conf import settings
from django.contrib import admin
from django.urls import include, path

urlpatterns = []
if settings.ADMIN_URL:
    urlpatterns.append(path(f"{settings.ADMIN_URL}/", admin.site.urls))
urlpatterns.append(path("", include("bio.urls")))
