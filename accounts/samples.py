from django.contrib.auth import get_user_model

from reading.models import Highlight

User = get_user_model()


def public_superuser_highlight():
    owners = User.objects.filter(is_profile_public=True, is_active=True, is_superuser=True)
    return (
        Highlight.objects.public()
        .filter(user__in=owners)
        .exclude(quotation="")
        .select_related("user", "source")
        .order_by("?")
        .first()
    )


def signup_sample_highlight():
    highlight = public_superuser_highlight()
    if highlight is None:
        return None

    return {
        "quotation": highlight.quotation,
        "article_title": highlight.article_title,
        "article_author": highlight.article_author,
        "observation": highlight.observation,
        "profile_name": highlight.user.display_name,
        "profile_url": highlight.user.get_absolute_url(),
    }