from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.http import require_POST

from reading.forms import CollectionForm, FavouriteFormSet, HighlightForm, save_collection
from reading.metadata import fetch_metadata
from reading.models import Highlight, UserFavouriteCollection
from reading.sources import normalize_url
from writing.forms import EssayForm
from writing.models import Essay
from .markdown import render_markdown
from .models import Publication


@method_decorator(login_required, name="dispatch")
class ManageEntries(View):
    model = Essay
    tab = "essays"
    search_fields = ("title", "markdown_content")

    def get(self, request):
        return self.render_list(request, "", request.GET.get("page"))

    def post(self, request):
        query = request.POST.get("q", "").strip()[:200]
        return self.render_list(request, query, request.POST.get("page"))

    def render_list(self, request, query, page):
        entries = self.model.objects.filter(user=request.user).order_by("-updated_at", "-pk")
        if self.model is Highlight:
            entries = entries.select_related("source")
        if query:
            criterion = Q()
            for field in self.search_fields:
                criterion |= Q(**{f"{field}__icontains": query})
            entries = entries.filter(criterion)
        return render(request, "private/list.html", {
            "tab": self.tab, "page_title": self.tab.capitalize(),
            "page_obj": Paginator(entries, 25).get_page(page), "query": query,
        })


class ManageHighlights(ManageEntries):
    model = Highlight
    tab = "highlights"
    search_fields = ("quotation", "observation", "source_title", "source_author", "source_publication",
                     "source__title", "source__author", "source__publication", "source__canonical_url")


@method_decorator(login_required, name="dispatch")
class EditEntry(View):
    model = Essay
    form_class = EssayForm
    tab = "essays"
    label = "essay"

    def dispatch(self, request, pk=None, **kwargs):
        items = self.model.objects.filter(user=request.user)
        if self.model is Highlight:
            items = items.select_related("source")
        self.entry = get_object_or_404(items, pk=pk) if pk is not None else None
        return super().dispatch(request, **kwargs)

    def show(self, request, form):
        return render(request, "private/edit.html", {
            "form": form, "entry": self.entry, "tab": self.tab, "kind": self.label,
            "page_title": f"{'Edit' if self.entry else 'New'} {self.label}",
        })

    def get(self, request):
        return self.show(request, self.form_class(instance=self.entry))

    def post(self, request):
        form = self.form_class(request.POST, instance=self.entry)
        if not form.is_valid():
            return self.show(request, form)
        if self.model is Highlight:
            status = Publication.PUBLIC if request.POST.get("action") == "publish" else Publication.PRIVATE
            entry = form.save_for(request.user, status)
        else:
            entry = form.save(commit=False)
            entry.user = request.user
            entry.save()
        messages.success(request, f"{self.label.capitalize()} saved.")
        return redirect(f"edit-{self.label}", pk=entry.pk)


class EditHighlight(EditEntry):
    model = Highlight
    form_class = HighlightForm
    tab = "highlights"
    label = "highlight"


@login_required
def entry_action(request, kind, pk, action):
    model = {"essay": Essay, "highlight": Highlight}[kind]
    entries = model.objects.filter(user=request.user)
    if model is Highlight:
        entries = entries.select_related("source")
    entry = get_object_or_404(entries, pk=pk)
    if action == "delete":
        if request.method == "POST":
            entry.delete()
            messages.success(request, f"{kind.capitalize()} deleted.")
            return redirect("manage-essays" if kind == "essay" else "manage-highlights")
        return render(request, "private/delete.html", {"kind": kind, "page_title": f"Delete {kind}"})
    context = {
        "entry": entry, "profile": request.user, "preview": True,
        "page_title": entry.title if kind == "essay" else "Highlight",
    }
    if kind == "essay":
        context["body"] = render_markdown(entry.markdown_content)
    return render(request, f"public/{kind}.html", context)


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
    return render(request, "private/bookmarklet.html", {
        "tab": "highlights", "page_title": "Save to Tippet",
    })
