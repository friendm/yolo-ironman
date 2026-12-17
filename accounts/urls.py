from django.contrib.auth import views as auth_views
from django.urls import path

from config.ratelimit import limit_posts

from . import free, views
from .forms import ResetPasswordForm

urlpatterns = [
    path("free/", free.free_signup, name="free_signup"),
    path("free/confirm/<str:token>/", free.free_confirm, name="free_confirm"),
    path("signup/", views.signup, name="signup"),
    path("account/", views.account, name="account"),
    path("password/set/", views.set_password, name="password_set"),
    path("login/", auth_views.LoginView.as_view(redirect_authenticated_user=True), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path(
        "password/reset/",
        limit_posts("password_reset")(
            auth_views.PasswordResetView.as_view(
                form_class=ResetPasswordForm,
                html_email_template_name="registration/password_reset_email_html.html",
            )
        ),
        name="password_reset",
    ),
    path("password/reset/sent/", auth_views.PasswordResetDoneView.as_view(), name="password_reset_done"),
    path(
        "password/reset/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(),
        name="password_reset_confirm",
    ),
    path("password/reset/done/", auth_views.PasswordResetCompleteView.as_view(), name="password_reset_complete"),
    path("password/change/", auth_views.PasswordChangeView.as_view(), name="password_change"),
    path("password/change/done/", auth_views.PasswordChangeDoneView.as_view(), name="password_change_done"),
]
