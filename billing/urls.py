from django.urls import path

from . import views

app_name = "billing"
urlpatterns = [
    path("subscribe/", views.subscribe, name="subscribe"),
    path("metro/", views.change_metro, name="change_metro"),
    path("success/", views.success, name="success"),
    path("portal/", views.portal, name="portal"),
    path("webhook/", views.webhook, name="webhook"),
]
