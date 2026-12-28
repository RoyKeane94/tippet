from django import forms
from django.contrib.auth.forms import AuthenticationForm, BaseUserCreationForm
from django.db.models.functions import Lower

from .models import User


class EmailLoginForm(AuthenticationForm):
    username = forms.EmailField(label="Email", widget=forms.EmailInput(attrs={"autofocus": True, "autocomplete": "email"}))

    def clean_username(self):
        return self.cleaned_data["username"].lower()


class SignupForm(BaseUserCreationForm):
    class Meta:
        model = User
        fields = ("email", "display_name")
        widgets = {
            "email": forms.EmailInput(attrs={"autocomplete": "email"}),
            "display_name": forms.TextInput(attrs={"autocomplete": "name"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.label_suffix = ""
        self.fields["display_name"].label = "Name"
        self.fields.pop("password2", None)

    def clean(self):
        cleaned_data = super().clean()
        if "password2" not in self.fields:
            password = cleaned_data.get("password1")
            if password:
                cleaned_data["password2"] = password
        return cleaned_data

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.alias(lower_email=Lower("email")).filter(lower_email=email).exists():
            raise forms.ValidationError("An account already uses this email.")
        return email


class AdminAccountCreationForm(SignupForm):
    username = forms.CharField(
        max_length=40, label="Username",
        help_text="Used in your page address.",
        widget=forms.TextInput(attrs={"autocomplete": "username", "autocapitalize": "none", "spellcheck": "false"}),
    )

    class Meta(SignupForm.Meta):
        fields = ("email", "username", "display_name")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["password2"] = forms.CharField(
            label="Confirm password",
            strip=False,
            widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        )

    def clean_username(self):
        return self.cleaned_data["username"].lower()


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("display_name", "biography", "website_url", "location", "social_url", "is_profile_public")
        labels = {
            "is_profile_public": "Make my profile public",
            "location": "Location",
            "website_url": "Website",
        }
        help_texts = {
            "is_profile_public": "Only published entries appear on your public page.",
            "biography": "Optional. Shown on your public page.",
            "website_url": "Optional.",
            "location": "Optional. City or region.",
        }
        widgets = {
            "biography": forms.Textarea(attrs={"rows": 4}),
            "is_profile_public": forms.CheckboxInput(attrs={"id": "profile-visibility"}),
        }


class DeleteAccountForm(forms.Form):
    password = forms.CharField(widget=forms.PasswordInput, label="Confirm your password")

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_password(self):
        if not self.user.check_password(self.cleaned_data["password"]):
            raise forms.ValidationError("Enter your current password.")
        return self.cleaned_data["password"]
