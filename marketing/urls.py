from django.urls import path

from . import outreach, views

app_name = "marketing"
urlpatterns = [
    path("privacy/", views.privacy, name="privacy"),
    path("terms/", views.terms, name="terms"),
    path("privacy/do-not-sell-or-share/", views.opt_out, name="opt_out"),
    path("bot/", views.bot, name="bot"),
    path("reddit/", views.reddit, name="reddit"),
    path("sample/<str:token>/", outreach.sample, name="sample"),
]
