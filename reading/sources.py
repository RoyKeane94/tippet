from urllib.parse import unquote_plus, urlsplit, urlunsplit

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

validate_http_url = URLValidator(schemes=["http", "https"])
TRACKING = frozenset({"fbclid", "gclid", "dclid", "msclkid", "mc_cid", "mc_eid"})


def normalize_url(url):
    url = url.strip()
    validate_http_url(url)
    try:
        parts = urlsplit(url)
        if parts.username is not None or parts.password is not None:
            raise ValidationError("Use a URL without embedded credentials.")
        host = parts.hostname.encode("idna").decode("ascii").lower()
        if ":" in host:
            host = f"[{host}]"
        port = parts.port
    except (ValueError, UnicodeError, AttributeError) as error:
        raise ValidationError("Enter a valid source URL.") from error
    if port is not None and (parts.scheme, port) not in {("https", 443), ("http", 80)}:
        host = f"{host}:{port}"
    query = "&".join(
        item for item in parts.query.split("&")
        if (key := unquote_plus(item.partition("=")[0]).lower()) not in TRACKING
        and not key.startswith("utm_")
    )
    normalized = urlunsplit((parts.scheme, host, parts.path or "/", query, parts.fragment))
    if len(normalized.encode("utf-8")) > 2000:
        raise ValidationError("Use a source URL of at most 2,000 bytes.")
    return normalized


def find_source(url):
    from .models import Source

    canonical = normalize_url(url)
    source, _ = Source.objects.get_or_create(canonical_url=canonical, defaults={"original_url": canonical})
    return source
