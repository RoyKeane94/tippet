from http.client import HTTPException

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.db import IntegrityError
from django.core.mail import send_mail
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.views.decorators.http import require_http_methods, require_POST

from core.models import Publication
from reading.forms import HighlightForm
from reading.models import Highlight

from .forms import DeleteAccountForm, ProfileForm, SignupForm
from .models import User
from .samples import signup_sample_highlight
from .services import create_signup_user


class VerificationToken(PasswordResetTokenGenerator):
    key_salt = "tippet.accounts.VerificationToken"

    def _make_hash_value(self, user, timestamp):
        return f"{user.pk}:{user.email}:{user.email_verified}:{timestamp}"


verification_token = VerificationToken()


def send_verification(request, user):
    path = reverse("verify", args=[urlsafe_base64_encode(force_bytes(user.pk)), verification_token.make_token(user)])
    try:
        send_mail("Verify your Tippet email", f"Verify your email address:\n\n{settings.SITE_URL}{path}",
                  settings.DEFAULT_FROM_EMAIL, [user.email])
    except (OSError, HTTPException):
        messages.error(request, "Email delivery is unavailable. You can resend the link from Settings.")
    else:
        messages.success(request, "Check your email for a verification link.")


@require_http_methods(["GET", "HEAD", "POST"])
def signup(request):
    if not settings.REGISTRATION_OPEN:
        raise Http404
    if request.user.is_authenticated:
        return redirect("onboarding" if not request.user.highlights.exists() else "manage-highlights")

    is_submission = request.method == "POST"
    form = SignupForm(request.POST if is_submission else None)
    if is_submission and form.is_valid():
        try:
            user = create_signup_user(form.save(commit=False))
        except IntegrityError:
            if not User.objects.filter(email=form.cleaned_data["email"]).exists():
                raise
            form.add_error("email", "An account already uses this email.")
        else:
            login(request, user)
            send_verification(request, user)
            return redirect("onboarding")
    return render(request, "accounts/signup.html", {
        "form": form,
        "page_title": "Start your collection",
        "signup_sample": signup_sample_highlight(),
    })


@require_http_methods(["GET", "POST"])
def verify(request, uid, token):
    try:
        user = User.objects.get(pk=force_str(urlsafe_base64_decode(uid)), is_active=True)
    except (User.DoesNotExist, ValueError, TypeError, OverflowError):
        raise Http404 from None
    if not verification_token.check_token(user, token):
        raise Http404
    if request.method == "POST":
        User.objects.filter(pk=user.pk, email=user.email).update(email_verified=True)
        messages.success(request, "Email verified.")
        return redirect("settings")
    return render(request, "accounts/verify.html", {"page_title": "Verify your email"})


@login_required
@require_POST
def resend(request):
    if not request.user.email_verified:
        send_verification(request, request.user)
    return redirect("settings")


@login_required
@require_POST
def profile_visibility(request):
    public = request.POST.get("is_profile_public") == "true"
    User.objects.filter(pk=request.user.pk).update(is_profile_public=public)
    request.user.is_profile_public = public
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({
            "is_profile_public": public,
            "share_url": request.build_absolute_uri(request.user.get_absolute_url()) if public else "",
        })
    messages.success(request, "Your profile is public." if public else "Your profile is now private.")
    next_url = request.POST.get("next")
    if next_url and next_url.startswith("/") and not next_url.startswith("//"):
        return redirect(next_url)
    return redirect("preview-profile")


@login_required
@require_http_methods(["GET", "POST"])
def onboarding(request):
    if request.user.highlights.exists():
        return redirect("manage-highlights")
    form = HighlightForm(request.POST or None)
    form.fields["quotation"].label = "Passage"
    form.fields["source_title"].label = "Title"
    form.fields["observation"].required = False
    if "observation" in form.fields:
        del form.fields["observation"]
    if "source_author" in form.fields:
        del form.fields["source_author"]
    if "source_publication" in form.fields:
        del form.fields["source_publication"]
    form.fields["quotation"].widget.attrs.setdefault("rows", 5)
    if request.method == "POST" and form.is_valid():
        form.save_for(request.user, Publication.PRIVATE)
        return redirect("onboarding-done")
    return render(request, "accounts/onboarding.html", {
        "form": form,
        "page_title": "Your first highlight",
    })


@login_required
@require_http_methods(["GET", "HEAD"])
def onboarding_done(request):
    highlight = Highlight.objects.filter(user=request.user).select_related("source").order_by("-created_at").first()
    if highlight is None:
        return redirect("onboarding")
    return render(request, "accounts/onboarding_done.html", {
        "highlight": highlight,
        "page_title": "Your collection",
    })


@login_required
@require_http_methods(["GET", "POST"])
def settings_view(request):
    form = ProfileForm(request.POST if request.method == "POST" else None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Settings saved.")
        return redirect("settings")
    return render(request, "accounts/settings.html", {"form": form, "page_title": "Settings"})


@login_required
@require_http_methods(["GET", "POST"])
def delete_account(request):
    form = DeleteAccountForm(request.POST if request.method == "POST" else None, user=request.user)
    if request.method == "POST" and form.is_valid():
        request.user.delete()
        logout(request)
        return redirect("home")
    return render(request, "accounts/delete.html", {"form": form, "page_title": "Delete account"})
