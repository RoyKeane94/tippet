from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction

from core.models import Publication
from core.publication import validate_selection
from .models import Highlight, UserFavourite, UserFavouriteCollection
from .sources import find_source, normalize_url


class SourceURLField(forms.URLField):
    def __init__(self, **kwargs):
        super().__init__(max_length=2000, assume_scheme="https", **kwargs)

    def clean(self, value):
        value = super().clean(value)
        return normalize_url(value) if value else ""


class ArticleForm(forms.Form):
    source_url = SourceURLField(label="Article URL")
    source_title = forms.CharField(label="Title", max_length=300, required=False)
    source_author = forms.CharField(label="Original author", max_length=200, required=False)
    source_publication = forms.CharField(label="Publication", max_length=200, required=False)

    @transaction.atomic
    def save_for(self, user, status):
        source = find_source(self.cleaned_data["source_url"])
        if Highlight.objects.filter(user=user, source=source).exists():
            raise ValidationError("That article is already in your collection.")
        return Highlight.objects.create(
            user=user,
            source=source,
            quotation="",
            source_title=self.cleaned_data["source_title"],
            source_author=self.cleaned_data["source_author"],
            source_publication=self.cleaned_data["source_publication"],
            status=status,
        )


class HighlightForm(forms.ModelForm):
    source_url = SourceURLField(label="Source URL", required=False)

    class Meta:
        model = Highlight
        fields = ("quotation", "source_url", "source_title", "source_author", "source_publication", "observation")
        labels = {"observation": "Note (optional)"}
        widgets = {"quotation": forms.Textarea(attrs={"rows": 4}), "observation": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.source_id:
            self.initial["source_url"] = self.instance.source.canonical_url

    @transaction.atomic
    def save_for(self, user, status):
        entry = self.save(commit=False)
        entry.user = user
        url = self.cleaned_data["source_url"]
        entry.source = find_source(url) if url else None
        entry.status = status
        entry.save()
        return entry


class CollectionForm(forms.ModelForm):
    class Meta:
        model = UserFavouriteCollection
        fields = ("introduction", "status")
        widgets = {"introduction": forms.Textarea(attrs={"rows": 3})}


class FavouriteForm(forms.Form):
    url = SourceURLField(label="Source URL", required=False)
    title = forms.CharField(max_length=300, required=False)
    author = forms.CharField(max_length=200, required=False)
    publication = forms.CharField(max_length=200, required=False)
    explanation = forms.CharField(max_length=4000, required=False, widget=forms.Textarea(attrs={"rows": 2}))

    def clean(self):
        data = super().clean()
        if not data.get("url") and any(data.get(key) for key in ("title", "author", "publication", "explanation")):
            self.add_error("url", "Add the source URL.")
        return data


FavouriteFormSet = forms.formset_factory(FavouriteForm, extra=5, max_num=5, validate_max=True, absolute_max=5)


@transaction.atomic
def save_collection(user, form, rows):
    validate_selection(form.cleaned_data["status"], len(rows))
    get_user_model().objects.select_for_update().get(pk=user.pk)
    collection, _ = UserFavouriteCollection.objects.get_or_create(user=user)
    collection.introduction = form.cleaned_data["introduction"]
    collection.status = form.cleaned_data["status"]
    collection.save()
    collection.selections.all().delete()
    sources = {url: find_source(url) for url in sorted({row["url"] for row in rows})}
    for position, row in enumerate(rows, 1):
        UserFavourite.objects.create(
            collection=collection, position=position, source=sources[row["url"]],
            source_title=row["title"], source_author=row["author"],
            source_publication=row["publication"], explanation=row["explanation"],
        )
    return collection
