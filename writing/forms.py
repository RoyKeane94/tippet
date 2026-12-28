from django import forms

from .models import Essay


class EssayForm(forms.ModelForm):
    class Meta:
        model = Essay
        fields = ("title", "markdown_content", "status")
        labels = {"markdown_content": "Essay"}
        help_texts = {"markdown_content": "Markdown supports headings, links, lists, quotations and footnotes."}
        widgets = {"markdown_content": forms.Textarea(attrs={"rows": 15})}
