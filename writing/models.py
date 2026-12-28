from uuid import uuid4

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils.text import slugify

from core.models import PersonalEntry


class Essay(PersonalEntry):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="essays")
    title = models.CharField(max_length=200)
    slug = models.SlugField(max_length=180, editable=False)
    markdown_content = models.TextField(max_length=100_000)

    class Meta:
        ordering = ("-published_at", "-pk")
        constraints = [models.UniqueConstraint(fields=["user", "slug"], name="essay_user_slug_unique")]
        indexes = [models.Index(fields=["user", "status", "-published_at"])]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = f"{slugify(self.title)[:140] or 'essay'}-{uuid4().hex[:12]}"
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("essay", args=[self.user.username, self.slug])

    def __str__(self):
        return self.title
