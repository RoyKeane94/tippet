from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.http import require_POST

from core.bookmarklet import bookmarklet_href
from core.models import Publication
from core.views import filter_reading_list, reading_list_entries
from reading.forms import ArticleForm, CollectionForm, FavouriteFormSet, HighlightForm, save_collection
from reading.metadata import fetch_metadata
from reading.models import Highlight, UserFavouriteCollection
from reading.sources import normalize_url


ESSAY_SEARCH_FIELDS = (
    "source_title", "source_author", "source_publication",
    "source__title", "source__author", "source__publication", "source__canonical_url",
)


@method_decorator(login_required, name="dispatch")
class ManageEssays(View):
    tab = "essays"

    def get(self, request):
        return self.render_list(request, "", request.GET.get("page"))

    def post(self, request):
        query = request.POST.get("q", "").strip()[:200]
        return self.render_list(request, query, request.POST.get("page"))

    def render_list(self, request, query, page):
        entries = filter_reading_list(
            reading_list_entries(request.user, workspace=True),
            query,
            ESSAY_SEARCH_FIELDS,
        )
        return render(request, "private/list.html", {
            "tab": self.tab,
            "page_title": "Essays",
            "page_obj": Paginator(entries, 25).get_page(page),
            "query": query,
            "show_search": bool(reading_list_entries(request.user, workspace=True)),
        })


@method_decorator(login_required, name="dispatch")
class ManageHighlights(View):
    tab = "highlights"
    search_fields = ("quotation", "observation", "source_title", "source_author", "source_publication",
                     "source__title", "source__author", "source__publication", "source__canonical_url")

    def get(self, request):
        return self.render_list(request, "", request.GET.get("page"))

    def post(self, request):
        query = request.POST.get("q", "").strip()[:200]
        return self.render_list(request, query, request.POST.get("page"))

    def render_list(self, request, query, page):
        entries = Highlight.objects.filter(user=request.user).select_related("source").order_by("-updated_at", "-pk")
        if query:
            criterion = Q()
            for field in self.search_fields:
                criterion |= Q(**{f"{field}__icontains": query})
            entries = entries.filter(criterion)
        return render(request, "private/list.html", {
            "tab": self.tab,
            "page_title": "Highlights",
            "page_obj": Paginator(entries, 25).get_page(page),
            "query": query,
            "show_search": True,
        })


@method_decorator(login_required, name="dispatch")
class AddEssay(View):
    tab = "essays"

    def show(self, request, form):
        return render(request, "private/add_article.html", {
            "form": form,
            "tab": self.tab,
            "page_title": "New essay",
        })

    def get(self, request):
        return self.show(request, ArticleForm())

    def post(self, request):
        form = ArticleForm(request.POST)
        if not form.is_valid():
            return self.show(request, form)
        status = Publication.PUBLIC if request.POST.get("action") == "publish" else Publication.PRIVATE
        try:
            form.save_for(request.user, status)
        except ValidationError as error:
            form.add_error("source_url", error.messages[0] if error.messages else str(error))
            return self.show(request, form)
        messages.success(request, "Article saved.")
        return redirect("manage-essays")


@method_decorator(login_required, name="dispatch")
class EditHighlight(View):
    model = Highlight
    form_class = HighlightForm
    tab = "highlights"
    label = "highlight"

    def dispatch(self, request, pk=None, **kwargs):
        items = Highlight.objects.filter(user=request.user).select_related("source")
        self.entry = get_object_or_404(items, pk=pk) if pk is not None else None
        return super().dispatch(request, **kwargs)

    def show(self, request, form):
        return render(request, "private/edit.html", {
            "form": form, "entry": self.entry, "tab": self.tab, "kind": self.label,
            "page_title": f"{'Edit' if self.entry else 'New'} {self.label}",
        })

    def get(self, request):
        initial = {}
        if self.entry is None:
            limits = {"quotation": 12_000, "source_url": 2000, "source_title": 300, "source_author": 200}
            for key, limit in limits.items():
                value = request.GET.get(key, "").strip()
                if value:
                    initial[key] = value[:limit]
        form = self.form_class(instance=self.entry, initial=initial or None)
        return self.show(request, form)

    def post(self, request):
        form = self.form_class(request.POST, instance=self.entry)
        if not form.is_valid():
            return self.show(request, form)
        status = Publication.PUBLIC if request.POST.get("action") == "publish" else Publication.PRIVATE
        creating = self.entry is None
        entry = form.save_for(request.user, status)
        messages.success(request, "Highlight saved.")
        if creating and request.POST.get("close_tab"):
            return redirect("highlight-saved")
        return redirect("edit-highlight", pk=entry.pk)


@login_required
def highlight_saved(request):
    return render(request, "private/highlight_saved.html", {"page_title": "Highlight saved"})


@login_required
def entry_action(request, kind, pk, action):
    entries = Highlight.objects.filter(user=request.user).select_related("source")
    entry = get_object_or_404(entries, pk=pk)
    if action == "delete":
        if request.method == "POST":
            entry.delete()
            messages.success(request, "Highlight deleted.")
            return redirect("manage-highlights")
        return render(request, "private/delete.html", {"kind": kind, "page_title": f"Delete {kind}"})
    return render(request, "public/highlight.html", {
        "entry": entry, "profile": request.user, "preview": True,
        "page_title": "Highlight",
    })


@login_required
def favourites(request):
    collection = UserFavouriteCollection.objects.filter(user=request.user).first()
    initial = [{
        "url": item.source.canonical_url, "title": item.source_title,
        "author": item.source_author, "publication": item.source_publication,
        "explanation": item.explanation,
    } for item in collection.selections.select_related("source")] if collection else []
    data = request.POST if request.method == "POST" else None
    form = CollectionForm(data, instance=collection)
    formset = FavouriteFormSet(data, initial=initial if data is None else None)
    if request.method == "POST" and form.is_valid() and formset.is_valid():
        rows = [row for row in formset.cleaned_data if row.get("url")]
        try:
            save_collection(request.user, form, rows)
        except ValidationError as error:
            form.add_error("status", error)
        else:
            messages.success(request, "My Five saved.")
            return redirect("manage-favourites")
    return render(request, "private/favourites.html", {
        "form": form, "formset": formset, "tab": "favourites", "page_title": "My Five",
    })


@login_required
@require_POST
def metadata(request):
    try:
        url = normalize_url(request.POST.get("source_url", ""))
    except ValidationError:
        return JsonResponse({}, status=400)
    if len(url) > 2000:
        return JsonResponse({}, status=400)
    return JsonResponse(fetch_metadata(url))


@login_required
def bookmarklet(request):
    capture_url = request.build_absolute_uri(reverse("capture"))
    return render(request, "private/bookmarklet.html", {
        "tab": "highlights",
        "page_title": "Save to Tippet",
        "bookmarklet_href": bookmarklet_href(capture_url),
    })