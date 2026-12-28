from itertools import count

from django.db import IntegrityError, transaction
from django.utils.text import slugify

from .models import RESERVED, User


def create_signup_user(user):
    """Allocate a permanent address and save a new public signup."""
    max_length = User._meta.get_field("username").max_length
    base = slugify(user.display_name).strip("-_")
    if len(base) < 2:
        base = f"{base}-reader" if base else "reader"

    for number in count(1):
        suffix = "" if number == 1 else f"-{number}"
        username = base[:max_length - len(suffix)].rstrip("-_") + suffix
        if username in RESERVED or User.objects.filter(username=username).exists():
            continue

        user.username = username
        try:
            with transaction.atomic():
                user.save(force_insert=True)
        except IntegrityError:
            # A simultaneous signup may have claimed this address after the lookup.
            if User.objects.filter(email=user.email).exists() or not User.objects.filter(username=username).exists():
                raise
        else:
            return user
