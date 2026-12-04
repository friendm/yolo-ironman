from django.urls import path

from . import public

app_name = "public"
urlpatterns = [
    path("", public.index, name="index"),
    path("<slug:state>/<slug:area>/", public.area, name="area"),
    path("<slug:state>/<slug:area>/<slug:target>/", public.area_target, name="area_target"),
]
