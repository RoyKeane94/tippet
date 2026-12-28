from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import Publication


def validate_selection(status, count, *, approved=True):
    if status == Publication.PUBLIC:
        if count != 5:
            raise ValidationError("Add exactly five selections before publishing.")
        if not approved:
            raise ValidationError("Record editorial approval before publishing.")


def prepare_edition(edition, count):
    validate_selection(edition.status, count, approved=edition.editorial_approval_recorded)
    if edition.status == Publication.PUBLIC and edition.publication_date is None:
        edition.publication_date = timezone.now()
