from django.urls import path

from . import views

app_name = "bio"

urlpatterns = [
    path("", views.home, name="home"),
    path("healthz", views.healthz, name="healthz"),
    path("robots.txt", views.robots, name="robots"),
    path("about", views.about, name="about"),
    path("terms", views.terms, name="terms"),
    path("privacy", views.privacy, name="privacy"),
    path("login", views.login_view, name="login"),
    path("login/<str:uidb64>/<str:token>", views.login_confirm, name="login_confirm"),
    path("logout", views.logout_view, name="logout"),
    path("edit", views.edit, name="edit"),
    path("setup", views.setup_start, name="setup"),
    path("setup/<slug:slug>", views.setup_step, name="setup_step"),
    path("edit/links/add", views.link_add, name="link_add"),
    path("edit/links/<int:link_id>", views.link_edit, name="link_edit"),
    path("edit/links/<int:link_id>/delete", views.link_delete, name="link_delete"),
    path("edit/links/<int:link_id>/<str:direction>", views.link_move, name="link_move"),
    path("edit/delete-account", views.delete_account, name="delete_account"),
    path("go/<int:link_id>", views.go, name="go"),
    # Public pages last, so the paths above always win.
    path("<str:handle>", views.page_view, name="page"),
    path("<str:handle>/contact.vcf", views.vcard, name="vcard"),
    path("<str:handle>/qr.<str:fmt>", views.qr, name="qr"),
    path("<str:handle>/license/<str:name>", views.license_photo, name="license_photo"),
    path("<str:handle>/logo/<str:name>", views.logo, name="logo"),
]
