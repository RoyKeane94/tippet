from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.utils.translation import gettext_lazy as _

from .forms import AdminAccountCreationForm
from .models import User


@admin.register(User)
class AccountAdmin(UserAdmin):
    add_form = AdminAccountCreationForm
    ordering = ("email",)
    list_display = ("email", "username", "display_name", "is_staff", "email_verified", "is_profile_public")
    readonly_fields = ("username", "last_login", "date_joined")
    fieldsets = (
        (None, {"fields": ("email", "username", "password")}),
        (_("Profile"), {"fields": ("display_name", "biography", "website_url", "location", "social_url", "is_profile_public", "email_verified")}),
        (_("Permissions"), {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}),
        (_("Dates"), {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = ((None, {"classes": ("wide",), "fields": ("email", "username", "display_name", "password1", "password2")}),)

    def get_readonly_fields(self, request, obj=None):
        return self.readonly_fields if obj else ()

    def save_model(self, request, obj, form, change):
        if change and "email" in form.changed_data:
            obj.email_verified = False
        super().save_model(request, obj, form, change)
