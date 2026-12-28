from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from core.models import Dated, Publication
from reading.models import Attribution, Source


class EditorialContributor(Dated):
    name = models.CharField(max_length=120)
    slug = models.SlugField(unique=True)
    profession = models.CharField(max_length=160)
    biography = models.TextField(max_length=4000)
    website_url = models.URLField(blank=True)
    internal_contact_email = models.EmailField(blank=True)
    optional_linked_user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    is_example = models.BooleanField(default=False)

    def __str__(self):
        return self.name


class EditionQuerySet(models.QuerySet):
    def public(self):
        return self.filter(
            status=Publication.PUBLIC, editorial_approval_recorded=True, publication_date__lte=timezone.now(),
        ).alias(selection_count=models.Count("selections")).filter(selection_count=5)


class EditorialEdition(Dated):
    contributor = models.OneToOneField(EditorialContributor, on_delete=models.CASCADE, related_name="edition")
    introduction = models.TextField(max_length=4000, blank=True)
    status = models.CharField(max_length=10, choices=Publication, default=Publication.DRAFT)
    editorial_approval_recorded = models.BooleanField(default=False)
    publication_date = models.DateTimeField(null=True, blank=True)

    objects = EditionQuerySet.as_manager()

    class Meta:
        ordering = ("-publication_date", "-pk")
        indexes = [models.Index(fields=["status", "-publication_date"])]
        constraints = [models.CheckConstraint(
            condition=~models.Q(status=Publication.PUBLIC) | models.Q(editorial_approval_recorded=True, publication_date__isnull=False),
            name="editorial_publish_requires_approval_and_date",
        )]

    def get_absolute_url(self):
        return reverse("edition", args=[self.contributor.slug])

    def __str__(self):
        return str(self.contributor)


class EditorialSelection(Attribution):
    edition = models.ForeignKey(EditorialEdition, on_delete=models.CASCADE, related_name="selections")
    source = models.ForeignKey(Source, on_delete=models.PROTECT)
    position = models.PositiveSmallIntegerField()
    explanation = models.TextField(max_length=4000)
    optional_quotation = models.TextField(max_length=4000, blank=True)

    class Meta:
        ordering = ("position",)
        constraints = [
            models.UniqueConstraint(
                fields=["edition", "position"], name="editorial_position_unique",
                deferrable=models.Deferrable.DEFERRED,
            ),
            models.CheckConstraint(condition=models.Q(position__range=(1, 5)), name="editorial_position_range"),
        ]
