from django.urls import path

from . import views

app_name = "sponsors"
urlpatterns = [
    path("s/<str:token>/", views.click, name="click"),
    path("advertise/", views.advertise, name="advertise"),
    path("advertise/thanks/", views.thanks, name="thanks"),
    path("sponsors/report/<str:token>/", views.report, name="report"),
]
