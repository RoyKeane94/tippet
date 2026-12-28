import uuid

from django.conf import settings
from django.db import models
from django.urls import reverse

from core.models import Dated, PersonalEntry
from .sources import normalize_url, validate_http_url


class Source(Dated):
    original_url = models.URLField(max_length=2000, validators=[validate_http_url])
    canonical_url = models.URLField(max_length=2000, unique=True, editable=False)
    title = models.CharField(max_length=300, blank=True)
    author = models.CharField(max_length=200, blank=True)
    publication = models.CharField(max_length=200, blank=True)
    publication_date = models.DateField(null=True, blank=True)

    def save(self, *args, **kwargs):
        self.canonical_url = normalize_url(self.original_url)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.title or self.canonical_url

    def display_title(self):
        if self.title:
            return self.title
        highlight = self.highlight_set.exclude(source_title="").order_by("-published_at").first()
        if highlight:
            return highlight.article_title
        return self.canonical_url

    def display_author(self):
        if self.author:
            return self.author
        highlight = self.highlight_set.exclude(source_author="").order_by("-published_at").first()
        return highlight.article_author if highlight else ""

    def public_savers(self):
        highlights = (
            Highlight.objects.public()
            .filter(source=self)
            .select_related("user")
            .order_by("-published_at", "-pk")
        )
        seen = set()
        savers = []
        for highlight in highlights:
            if highlight.user_id in seen:
                continue
            seen.add(highlight.user_id)
            savers.append(highlight.user)
        return savers


class Attribution(models.Model):
    source_title = models.CharField("Article title", max_length=300, blank=True)
    source_author = models.CharField("Original author", max_length=200, blank=True)
    source_publication = models.CharField("Publication", max_length=200, blank=True)

    class Meta:
        abstract = True

    @property
    def article_title(self):
        return self.source_title or (self.source.title or self.source.canonical_url if self.source else "")

    @property
    def article_author(self):
        return self.source_author or (self.source.author if self.source else "")

    @property
    def article_publication(self):
        return self.source_publication or (self.source.publication if self.source else "")


class Highlight(PersonalEntry, Attribution):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="highlights")
    source = models.ForeignKey(Source, null=True, blank=True, on_delete=models.PROTECT)
    quotation = models.TextField(max_length=12_000, blank=True)
    observation = models.TextField(max_length=12_000, blank=True)
    public_identifier = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)

    class Meta:
        ordering = ("-created_at", "-pk")
        indexes = [models.Index(fields=["user", "status", "-created_at"])]

    def get_absolute_url(self):
        return reverse("highlight", args=[self.user.username, self.public_identifier])


class UserFavouriteCollection(PersonalEntry):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="favourites")
    introduction = models.TextField(max_length=4000, blank=True)

    @classmethod
    def complete(cls, queryset):
        return queryset.alias(selection_count=models.Count("selections")).filter(selection_count=5)

    @classmethod
    def public(cls):
        return cls.complete(cls.objects.public())


class UserFavourite(Dated, Attribution):
    collection = models.ForeignKey(UserFavouriteCollection, on_delete=models.CASCADE, related_name="selections")
    source = models.ForeignKey(Source, on_delete=models.PROTECT)
    position = models.PositiveSmallIntegerField()
    explanation = models.TextField(max_length=4000, blank=True)

    class Meta:
        ordering = ("position",)
        constraints = [
            models.UniqueConstraint(fields=["collection", "position"], name="favourite_position_unique"),
            models.CheckConstraint(condition=models.Q(position__range=(1, 5)), name="favourite_position_range"),
        ]
