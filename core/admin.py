from django.contrib import admin

from .models import ContactMessage, ErrorLog


@admin.register(ErrorLog)
class ErrorLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "status_code", "path", "method", "user")
    list_filter = ("status_code",)
    search_fields = ("path", "message")
    readonly_fields = (
        "created_at", "updated_at", "status_code", "path", "method", "message", "traceback", "user",
    )

    def has_add_permission(self, request):
        return False


@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ("created_at", "name", "email", "subject", "user")
    search_fields = ("name", "email", "subject", "message")
    readonly_fields = ("created_at", "updated_at", "user")