from itertools import groupby

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.syndication.views import Feed
from django.core.paginator import Paginator
from django.db import connection
from django.db.models import Count
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.html import escape
from django.utils.text import Truncator
from django.utils.timezone import localtime
from django.views.decorators.http import require_http_methods, require_safe

from accounts.models import User
from editorial.models import EditorialEdition
from reading.models import Highlight, Source, UserFavouriteCollection
from .examples import ExampleProfile, example_items
from .forms import ContactForm
from .navigation import neighbours


def public_profiles():
    return User.objects.filter(is_profile_public=True, is_active=True)


def summary(text, fallback):
    return Truncator(" ".join(text.split())).chars(155) if text else fallback


def publication_year_groups(entries, field):
    def publication_year(entry):
        timestamp = entry[field] if isinstance(entry, dict) else getattr(entry, field)
        return localtime(timestamp).year

    return [(year, list(rows)) for year, rows in groupby(entries, publication_year)]


def highlight_group_key(entry):
    source_id = getattr(entry, "source_id", None)
    if source_id:
        return ("source", source_id)
    source = entry.get("source") if isinstance(entry, dict) else getattr(entry, "source", None)
    url = ""
    if isinstance(source, dict):
        url = source.get("canonical_url") or ""
    elif source is not None:
        url = source.canonical_url
    if url:
        return ("url", url)
    title = entry.get("article_title", "") if isinstance(entry, dict) else entry.article_title
    author = entry.get("article_author", "") if isinstance(entry, dict) else entry.article_author
    return ("text", title, author)


def consecutive_highlight_groups(entries):
    groups = []
    for entry in entries:
        key = highlight_group_key(entry)
        if groups and groups[-1][0] == key:
            groups[-1][1].append(entry)
        else:
            groups.append([key, [entry]])
    return [items for _, items in groups]


def filter_essays_by_author(entries, author):
    if not author:
        return entries
    author_key = author.casefold()
    filtered = []
    for entry in entries:
        name = entry.article_author if hasattr(entry, "article_author") else entry.get("article_author", "")
        if (name or "").casefold() == author_key:
            filtered.append(entry)
    return filtered


def essay_highlight_counts(person, source_ids, *, preview=False):
    if not source_ids:
        return {}
    queryset = Highlight.objects.filter(user=person, source_id__in=source_ids).exclude(quotation="")
    if not preview:
        queryset = queryset.public()
    return dict(queryset.values("source_id").annotate(total=Count("id")).values_list("source_id", "total"))


def reading_list_entries(user, *, workspace=False, preview=False):
    if workspace:
        queryset = Highlight.objects.filter(user=user, source__isnull=False)
    elif preview:
        queryset = Highlight.objects.filter(user=user, source__isnull=False)
    else:
        queryset = Highlight.objects.public().filter(user=user, source__isnull=False)
        queryset = queryset.order_by("-published_at", "-pk")
        seen = set()
        entries = []
        for highlight in queryset.select_related("source"):
            if highlight.source_id in seen:
                continue
            seen.add(highlight.source_id)
            entries.append(highlight)
        return entries
    queryset = queryset.select_related("source").order_by("-updated_at", "-published_at", "-pk")
    seen = set()
    entries = []
    for highlight in queryset:
        if highlight.source_id in seen:
            continue
        seen.add(highlight.source_id)
        entries.append(highlight)
    return entries


def filter_reading_list(entries, query, fields):
    if not query:
        return entries
    lowered = query.casefold()
    filtered = []
    for entry in entries:
        for field in fields:
            value = entry
            for part in field.split("__"):
                value = getattr(value, part, "") if value is not None else ""
            if lowered in str(value).casefold():
                filtered.append(entry)
                break
    return filtered


def visible_profile_tabs(person, preview=False):
    if preview:
        tabs = ["essays", "highlights"]
        if UserFavouriteCollection.objects.filter(user=person).exists():
            tabs.append("favourites")
        return tabs
    tabs = []
    if reading_list_entries(person):
        tabs.append("essays")
    if Highlight.objects.public().filter(user=person).exists():
        tabs.append("highlights")
    if UserFavouriteCollection.complete(UserFavouriteCollection.public().filter(user=person)).exists():
        tabs.append("favourites")
    return tabs


def profile_favourites(person, preview=False):
    queryset = UserFavouriteCollection.objects.filter(user=person)
    if preview:
        return queryset.first()
    return UserFavouriteCollection.complete(queryset.public()).first()


def profile_tab_url(person, tab, preview=False):
    if preview:
        return reverse("preview-profile" if tab == "essays" else f"preview-{tab}")
    if tab == "essays":
        return reverse("profile", args=[person.username])
    return reverse(f"profile-{tab}", args=[person.username])


def render_profile(request, person, tab, preview=False):
    if tab not in {"essays", "highlights", "favourites"}:
        raise Http404
    visible = visible_profile_tabs(person, preview=preview)
    if tab not in visible:
        if not visible:
            if not preview:
                raise Http404
            tab = "essays"
        else:
            return redirect(profile_tab_url(person, visible[0], preview=preview))
    context = profile_context(request, person, tab, preview=preview, visible_tabs=visible)
    return render(request, "public/profile.html", context)


def profile_context(request, person, tab, preview=False, visible_tabs=None):
    collection = profile_favourites(person, preview=preview)
    visible_tabs = visible_tabs or visible_profile_tabs(person, preview=preview)
    context = {
        "profile": person,
        "tab": tab,
        "visible_tabs": visible_tabs,
        "show_favourites": "favourites" in visible_tabs,
        "preview": preview,
        "public_profile": not preview,
        "page_title": person.display_name,
        "description": summary(person.biography, f"Reading from {person.display_name}."),
        "share_url": request.build_absolute_uri(person.get_absolute_url()),
    }
    if tab == "favourites":
        if not collection:
            raise Http404
        context.update(collection=collection, selections=collection.selections.select_related("source"))
        return context
    if tab == "essays":
        entries = reading_list_entries(person, preview=preview)
        author_filter = request.GET.get("author", "").strip()[:200]
        entries = filter_essays_by_author(entries, author_filter)
        page = Paginator(entries, 25).get_page(request.GET.get("page"))
        source_ids = [entry.source_id for entry in page if getattr(entry, "source_id", None)]
        counts = essay_highlight_counts(person, source_ids, preview=preview)
        for entry in page:
            entry.saved_passage_count = counts.get(entry.source_id, 0)
        context.update(
            page_obj=page,
            groups=publication_year_groups(page, "published_at"),
            author_filter=author_filter,
        )
        return context
    queryset = Highlight.objects.published() if preview else Highlight.objects.public()
    entries = queryset.filter(user=person).exclude(quotation="").select_related("source").order_by("-created_at", "-pk")
    page = Paginator(entries, 25).get_page(request.GET.get("page"))
    context["page_obj"] = page
    context["highlight_groups"] = consecutive_highlight_groups(list(page))
    return context


def example_context(tab, *, limit=None):
    items = example_items(tab)[:limit]
    context = {
        "profile": ExampleProfile(), "tab": tab, "example": True,
        "show_favourites": True, "visible_tabs": ["essays", "highlights", "favourites"],
        "page_title": "Example · Tippet",
        "selections": items if tab == "favourites" else [],
    }
    if tab == "highlights":
        context["highlight_groups"] = consecutive_highlight_groups(items)
    else:
        context["groups"] = [(2025, items)]
    return context


PROFILE_TABS = (("essays", "Essays"), ("highlights", "Highlights"), ("favourites", "My Five"))


def featured_profile_context(tab="essays", *, limit=3, author=""):
    person = public_profiles().filter(is_superuser=True).order_by("pk").first()
    if not person:
        return None

    collection = UserFavouriteCollection.public().filter(user=person).first()
    if tab == "favourites" and collection is None:
        tab = "essays"
    context = {
        "profile": person, "tab": tab, "url": person.get_absolute_url(),
        "show_favourites": collection is not None, "example": False,
        "visible_tabs": visible_profile_tabs(person),
        "author_filter": author,
    }
    if tab == "favourites":
        selections = list(collection.selections.select_related("source"))
        if not selections:
            return None
        context.update(collection=collection, selections=selections)
    elif tab == "highlights":
        entries = list(person.highlights.public().exclude(quotation="").select_related("source")[:limit])
        if not entries:
            return None
        context["highlight_groups"] = consecutive_highlight_groups(entries)
    else:
        entries = filter_essays_by_author(reading_list_entries(person)[:limit], author)
        if not entries:
            return None
        counts = essay_highlight_counts(person, [entry.source_id for entry in entries])
        for entry in entries:
            entry.saved_passage_count = counts.get(entry.source_id, 0)
        context["groups"] = publication_year_groups(entries, "published_at")
    return context


@require_safe
def home(request):
    tab = request.GET.get("view", "essays")
    if tab not in {"essays", "highlights", "favourites"}:
        tab = "essays"
    author_filter = request.GET.get("author", "").strip()[:200]
    featured = featured_profile_context(
        tab,
        limit=2 if tab == "highlights" else 4,
        author=author_filter,
    )
    return render(request, "public/home.html", {
        "page_title": "Tippet", "description": "Keep the passages you find interesting, remember where you found them and share your collection with others.",
        "featured": featured,
    })


def example(request, tab="essays", legacy=False):
    if tab not in {"essays", "highlights", "favourites"}:
        raise Http404
    if legacy:
        return redirect("example") if tab == "essays" else redirect("example-tab", tab=tab)
    context = example_context(tab)
    if tab == "essays":
        author_filter = request.GET.get("author", "").strip()[:200]
        items = filter_essays_by_author(example_items("essays"), author_filter)
        demo_counts = (12, 4, 2, 1)
        for index, item in enumerate(items):
            item["saved_passage_count"] = demo_counts[index % len(demo_counts)]
        context["groups"] = publication_year_groups(items, "published_at")
        context["author_filter"] = author_filter
    return render(request, "public/example.html", context)


def profile(request, username, tab="essays"):
    person = get_object_or_404(public_profiles(), username=username)
    return render_profile(request, person, tab)


@login_required
def preview_profile(request, tab="essays"):
    return render_profile(request, request.user, tab, preview=True)


def render_profile_reading(request, person, source, *, preview=False):
    queryset = Highlight.objects.filter(user=person, source=source).select_related("source")
    if not preview:
        queryset = queryset.public()
    if not queryset.exists():
        raise Http404
    highlights = list(queryset.order_by("-created_at", "-pk"))
    passages = [item for item in highlights if item.quotation.strip() or item.observation.strip()]
    name = person.display_name
    return render(request, "public/reading.html", {
        "profile": person,
        "source": source,
        "highlights": passages or highlights,
        "publication": source.publication or next(
            (item.source_publication for item in highlights if item.source_publication), ""
        ),
        "preview": preview,
        "public_profile": not preview,
        "page_title": f"{source.display_title()} · {name}",
        "description": summary(passages[0].quotation if passages else "", f"Reading notes from {name}."),
    })


@login_required
def preview_reading(request, pk):
    source = get_object_or_404(Source, pk=pk)
    return render_profile_reading(request, request.user, source, preview=True)


def profile_reading(request, username, pk):
    person = get_object_or_404(public_profiles(), username=username)
    source = get_object_or_404(Source, pk=pk)
    return render_profile_reading(request, person, source, preview=False)


def article(request, pk):
    source = get_object_or_404(Source, pk=pk)
    savers = source.public_savers()
    return render(request, "public/article.html", {
        "source": source,
        "savers": savers,
        "save_count": len(savers),
        "page_title": source.display_title(),
        "description": f"Saved by {len(savers)} reader{'s' if len(savers) != 1 else ''} on Tippet.",
    })


def highlight(request, username, identifier):
    entry = get_object_or_404(Highlight.objects.public().select_related("user", "source"),
                              user__username=username, public_identifier=identifier)
    return render(request, "public/highlight.html", {
        "entry": entry, "profile": entry.user, "page_title": f"{entry.article_title or 'Highlight'} · {entry.user.display_name}",
        "description": summary(entry.quotation, "A passage saved on Tippet."),
    })


def five(request):
    editions = EditorialEdition.objects.public().select_related("contributor").order_by("-publication_date", "-pk")
    return render(request, "public/five.html", {
        "page_title": "The Tippet Five", "description": "Five pieces. A lifetime of reading.",
        "page_obj": Paginator(editions, 25).get_page(request.GET.get("page")),
    })


def edition(request, slug):
    editions = EditorialEdition.objects.public().select_related("contributor").order_by("-publication_date", "-pk")
    item = get_object_or_404(editions, contributor__slug=slug)
    return render(request, "public/edition.html", {
        "edition": item, "selections": item.selections.select_related("source"),
        "page_title": f"{item.contributor.name} · The Tippet Five",
        "description": summary(item.contributor.biography, "Five pieces selected for The Tippet Five."),
        **neighbours(editions, item, "publication_date"),
    })


class ProfileFeed(Feed):
    def get_object(self, request, username):
        return get_object_or_404(public_profiles(), username=username)

    def title(self, obj):
        return obj.display_name

    def link(self, obj):
        return obj.get_absolute_url()

    def description(self, obj):
        return f"Essays and highlights from {obj.display_name}."

    def items(self, obj):
        return Highlight.objects.public().filter(user=obj).select_related("user", "source").order_by("-published_at", "-pk")[:20]

    def item_title(self, item):
        return item.article_title or "Highlight"

    def item_description(self, item):
        return f"<blockquote>{escape(item.quotation)}</blockquote><p>{escape(item.observation)}</p>"

    def item_pubdate(self, item):
        return item.published_at


@login_required
def export(request):
    user = request.user

    def attribution(item):
        return {
            "url": item.source.canonical_url if item.source else None, "title": item.article_title,
            "author": item.article_author, "publication": item.article_publication,
        }

    collection = UserFavouriteCollection.objects.filter(user=user).first()
    response = JsonResponse({
        "profile": {key: getattr(user, key) for key in (
            "email", "username", "display_name", "biography", "website_url", "location", "social_url", "is_profile_public", "date_joined",
        )},
        "highlights": [{
            "source": attribution(item), **{key: getattr(item, key) for key in (
                "quotation", "observation", "status", "public_identifier", "created_at", "updated_at", "published_at",
            )},
        } for item in user.highlights.select_related("source")],
        "favourites": {
            "introduction": collection.introduction, "status": collection.status, "published_at": collection.published_at,
            "selections": [{"source": attribution(item), "position": item.position, "explanation": item.explanation}
                           for item in collection.selections.select_related("source")],
        } if collection else None,
    }, json_dumps_params={"indent": 2, "ensure_ascii": False})
    response["Content-Disposition"] = 'attachment; filename="tippet-export.json"'
    return response


def robots(request):
    
    sitemap = settings.SITE_URL + reverse("sitemap")
    return HttpResponse(
        f"User-agent: *\nDisallow: /account/\nDisallow: /manage/\nDisallow: /admin/\nSitemap: {sitemap}\n",
        content_type="text/plain",
    )


def health(request):
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return HttpResponse("ok", content_type="text/plain")


def capture(request):
    return render(request, "private/capture.html", {"page_title": "Save to Tippet"})


@require_http_methods(["GET", "POST"])
def contact(request):
    initial = {}
    if request.user.is_authenticated:
        initial = {"name": request.user.display_name, "email": request.user.email}
    form = ContactForm(request.POST or None, initial=initial if request.method != "POST" else None)
    if request.method == "POST" and form.is_valid():
        message = form.save(commit=False)
        if request.user.is_authenticated:
            message.user = request.user
        message.save()
        messages.success(request, "Thanks — your message is saved and we’ll be in touch.")
        return redirect("contact")
    return render(request, "public/contact.html", {
        "page_title": "Contact us",
        "description": "Questions, feedback, or problems with Tippet — send us a note.",
        "form": form,
    })
