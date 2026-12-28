from django.conf import settings
from django.contrib.auth import views as auth
from django.urls import path

from core.views import export
from . import views
from .forms import EmailLoginForm


class PasswordReset(auth.PasswordResetView):
    def form_valid(self, form):
        protocol, host = settings.SITE_URL.split("://", 1)
        self.extra_email_context = {"domain": host, "protocol": protocol}
        return super().form_valid(form)



urlpatterns = [
    path("signup/", views.signup, name="signup"),
    path("start/", views.onboarding, name="onboarding"),
    path("start/done/", views.onboarding_done, name="onboarding-done"),
    path("login/", auth.LoginView.as_view(authentication_form=EmailLoginForm, extra_context={"page_title": "Sign in"}), name="login"),
    path("logout/", auth.LogoutView.as_view(), name="logout"),
    path("verify/<str:uid>/<str:token>/", views.verify, name="verify"),
    path("verify/resend/", views.resend, name="resend-verification"),
    path("settings/", views.settings_view, name="settings"),
    path("delete/", views.delete_account, name="delete-account"),
    path("export/", export, name="export"),
    path("password/change/", auth.PasswordChangeView.as_view(), name="password_change"),
    path("password/change/done/", auth.PasswordChangeDoneView.as_view(), name="password_change_done"),
    path("password/reset/", PasswordReset.as_view(), name="password_reset"),
    path("password/reset/sent/", auth.PasswordResetDoneView.as_view(), name="password_reset_done"),
    path("password/reset/<uidb64>/<token>/", auth.PasswordResetConfirmView.as_view(), name="password_reset_confirm"),
    path("password/reset/complete/", auth.PasswordResetCompleteView.as_view(), name="password_reset_complete"),
]
