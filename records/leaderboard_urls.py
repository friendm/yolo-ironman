from django.urls import path

from . import leaderboard as views

app_name = "leaderboards"
urlpatterns = [
    path("", views.index, name="index"),
    path("<slug:state>/<slug:area>/", views.area, name="area"),
]
