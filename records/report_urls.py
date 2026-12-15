from django.urls import path

from . import reports as views

app_name = "reports"
urlpatterns = [
    path("", views.index, name="index"),
    path("<slug:state>/<slug:area>/", views.area, name="area"),
    path("<slug:state>/<slug:area>/<str:ym>/", views.month, name="month"),
    path("<slug:state>/<slug:area>/<str:ym>/card.png", views.card, name="card"),
]
