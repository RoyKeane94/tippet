from django import forms
from django.contrib import admin
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.forms.models import BaseInlineFormSet
from django.shortcuts import get_object_or_404, render
from django.urls import path, reverse

from core.publication import prepare_edition
from reading.forms import SourceURLField
from reading.sources import find_source
from .models import EditorialContributor, EditorialEdition, EditorialSelection


class Selections(BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        if self.instance.pk:
            saved_ids = set(self.get_queryset().values_list("pk", flat=True))
            submitted_ids = {form.instance.pk for form in self.initial_forms}
            if saved_ids != submitted_ids or len(self.initial_forms) != len(saved_ids):
                raise ValidationError("These selections changed. Reload the edition and try again.")
        rows = [form for form in self.forms if form.cleaned_data and not form.cleaned_data.get("DELETE")]
        positions = [form.cleaned_data["position"] for form in rows]
        if len(set(positions)) != len(positions):
            raise ValidationError("Each selection needs a different position from 1 to 5.")
        prepare_edition(self.instance, len(rows))


class SelectionForm(forms.ModelForm):
    source_url = SourceURLField(label="Source URL")

    class Meta:
        model = EditorialSelection
        fields = ("position", "source_url", "source_title", "source_author", "source_publication",
                  "explanation", "optional_quotation")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.source_id:
            self.initial["source_url"] = self.instance.source.canonical_url

    def save(self, commit=True):
        entry = super().save(commit=False)
        entry.source = find_source(self.cleaned_data["source_url"])
        if commit:
            entry.save()
        return entry


class SelectionInline(admin.StackedInline):
    model = EditorialSelection
    form = SelectionForm
    formset = Selections
    extra = 5
    max_num = 5

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("source")


class EditionForm(forms.ModelForm):
    class Meta:
        model = EditorialEdition
        fields = "__all__"

    def _get_validation_exclusions(self):
        # Inline validation sets this before the edition is written.
        return super()._get_validation_exclusions() | {"publication_date"}


@admin.register(EditorialEdition)
class EditionAdmin(admin.ModelAdmin):
    form = EditionForm
    inlines = [SelectionInline]
    list_display = ("contributor", "status", "editorial_approval_recorded", "publication_date")
    list_filter = ("status", "editorial_approval_recorded")
    autocomplete_fields = ("contributor",)
    change_form_template = "admin/edition_change.html"

    def get_urls(self):
        return [
            path("<int:pk>/preview/", self.admin_site.admin_view(self.preview), name="editorial_preview"),
            *super().get_urls(),
        ]

    @transaction.atomic
    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        if request.method == "POST" and object_id and object_id.isdecimal():
            self.model.objects.select_for_update().filter(pk=object_id).first()
        context = dict(extra_context or {})
        if object_id and object_id.isdecimal():
            context["preview_url"] = reverse("admin:editorial_preview", args=[object_id])
        return super().changeform_view(request, object_id, form_url, context)

    def preview(self, request, pk):
        edition = get_object_or_404(EditorialEdition.objects.select_related("contributor"), pk=pk)
        if not self.has_view_or_change_permission(request, edition):
            raise PermissionDenied
        return render(request, "public/edition.html", {
            "edition": edition, "page_title": edition.contributor.name, "preview": True,
            "selections": edition.selections.select_related("source"),
        })


@admin.register(EditorialContributor)
class ContributorAdmin(admin.ModelAdmin):
    search_fields = ("name", "profession")
    list_display = ("name", "profession", "is_example")
    prepopulated_fields = {"slug": ("name",)}

    def get_readonly_fields(self, request, obj=None):
        return ("slug",) if obj else ()

    def get_prepopulated_fields(self, request, obj=None):
        return {} if obj else super().get_prepopulated_fields(request, obj)


admin.site.site_header = "Tippet administration"
