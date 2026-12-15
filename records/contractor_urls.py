from django.urls import path

from . import badges
from . import contractor_pages as views

app_name = "contractors"
urlpatterns = [
    path("", views.index, name="index"),
    path("follow/<int:pk>/", views.follow, name="follow"),
    path("<slug:state>/", views.state_index, name="state"),
    path("<slug:state>/<slug:slug>/", views.detail, name="detail"),
    path("<slug:state>/<slug:slug>/badge/", badges.badge_page, name="badge"),
]
