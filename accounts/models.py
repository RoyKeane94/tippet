import re

from django.contrib.auth.models import AbstractUser, UserManager
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.functions import Lower
from urllib.parse import urlparse

from django.urls import reverse

RESERVED = frozenset("admin sample five login logout signup settings account dashboard api about privacy terms static media manage example health robots sitemap www mail support".split())


def validate_username(value):
    if value.lower() in RESERVED or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{1,39}", value):
        raise ValidationError("Use 2–40 lowercase letters, digits, underscores or hyphens. Choose an unreserved name.")


class AccountManager(UserManager):
    def _create_user_object(self, username, email, password, **extra_fields):
        username = username.strip().lower()
        validate_username(username)
        if not email:
            raise ValueError("An email address is required.")
        return super()._create_user_object(username, email.strip().lower(), password, **extra_fields)


class User(AbstractUser):
    username = models.CharField(max_length=40, unique=True, validators=[validate_username])
    email = models.EmailField(unique=True)
    display_name = models.CharField(max_length=100)
    biography = models.TextField(max_length=600, blank=True)
    website_url = models.URLField(blank=True)
    location = models.CharField(max_length=100, blank=True)
    social_url = models.URLField(blank=True)
    is_profile_public = models.BooleanField(default=True)
    email_verified = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    objects = AccountManager()
    EMAIL_FIELD = "email"
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["username", "display_name"]

    class Meta:
        constraints = [
            models.UniqueConstraint(Lower("email"), name="account_email_ci_unique"),
            models.CheckConstraint(condition=models.Q(username=Lower("username")), name="username_lowercase"),
        ]

    def save(self, *args, **kwargs):
        self.username = self.username.strip().lower()
        validate_username(self.username)
        self.email = self.email.strip().lower()
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("profile", args=[self.username])

    def website_label(self):
        if not self.website_url:
            return ""
        host = urlparse(self.website_url).netloc or urlparse(self.website_url).path
        return host.removeprefix("www.")
