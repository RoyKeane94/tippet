from django.conf import settings
from django.db import models
from django.utils import timezone


class Dated(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Publication(models.TextChoices):
    DRAFT = "draft", "Draft"
    PRIVATE = "private", "Private"
    PUBLIC = "public", "Published"


class PersonalQuerySet(models.QuerySet):
    def published(self):
        return self.filter(status=Publication.PUBLIC, published_at__lte=timezone.now())

    def public(self):
        return self.published().filter(user__is_profile_public=True, user__is_active=True)


class PersonalEntry(Dated):
    status = models.CharField(max_length=10, choices=Publication, default=Publication.DRAFT)
    published_at = models.DateTimeField(blank=True, null=True)

    objects = PersonalQuerySet.as_manager()

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if self.status == Publication.PUBLIC and self.published_at is None:
            self.published_at = timezone.now()
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = {*kwargs["update_fields"], "published_at"}
        super().save(*args, **kwargs)


class ErrorLog(Dated):
    status_code = models.PositiveSmallIntegerField()
    path = models.CharField(max_length=2048)
    method = models.CharField(max_length=10, default="GET")
    message = models.TextField(blank=True)
    traceback = models.TextField(blank=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, blank=True, null=True, on_delete=models.SET_NULL, related_name="error_logs",
    )

    class Meta:
        ordering = ("-created_at",)
        verbose_name = "error log entry"

    def __str__(self):
        return f"{self.status_code} {self.path}"


class ContactMessage(Dated):
    name = models.CharField(max_length=120)
    email = models.EmailField()
    subject = models.CharField(max_length=200, blank=True)
    message = models.TextField()
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, blank=True, null=True, on_delete=models.SET_NULL, related_name="contact_messages",
    )

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.name} · {self.subject or 'Message'}"
