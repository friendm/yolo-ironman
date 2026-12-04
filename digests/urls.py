from django.urls import path

from . import views

app_name = "digests"
urlpatterns = [
    path("settings/", views.preferences, name="preferences"),
    path("export.csv", views.export_csv, name="export"),
    path("unsubscribe/<str:token>/", views.unsubscribe, name="unsubscribe"),
]
