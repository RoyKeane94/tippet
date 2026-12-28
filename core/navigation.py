from django.db.models import Q


def neighbours(queryset, entry, field):
    value = getattr(entry, field)
    if value is None:
        return {}
    earlier = Q(**{f"{field}__lt": value}) | Q(**{field: value, "pk__lt": entry.pk})
    later = Q(**{f"{field}__gt": value}) | Q(**{field: value, "pk__gt": entry.pk})
    return {
        "previous": queryset.filter(earlier).order_by(f"-{field}", "-pk").first(),
        "next": queryset.filter(later).order_by(field, "pk").first(),
    }
