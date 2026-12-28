import traceback

from django.shortcuts import render

from .models import ErrorLog


def record_error(request, status_code, *, message="", exc=None):
    traceback_text = ""
    if exc is not None:
        message = message or str(exc)
        traceback_text = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    user = request.user if getattr(request, "user", None) and request.user.is_authenticated else None
    ErrorLog.objects.create(
        status_code=status_code,
        path=getattr(request, "path", "")[:2048],
        method=getattr(request, "method", "GET")[:10],
        message=message[:10000],
        traceback=traceback_text[:50000],
        user=user,
    )


def error_response(request, status_code, template, title, description):
    return render(request, template, {
        "page_title": title,
        "description": description,
        "error_title": title,
        "error_description": description,
        "status_code": status_code,
    }, status=status_code)


def page_not_found(request, exception):
    record_error(request, 404, message=str(exception) if exception else "Not found")
    return error_response(
        request, 404, "public/errors/404.html",
        "Page not found",
        "That address is not on Tippet, or the page is no longer public.",
    )


def permission_denied(request, exception):
    record_error(request, 403, message=str(exception))
    return error_response(
        request, 403, "public/errors/403.html",
        "Access denied",
        "You do not have permission to view this page.",
    )


def bad_request(request, exception):
    record_error(request, 400, message=str(exception))
    return error_response(
        request, 400, "public/errors/400.html",
        "Bad request",
        "The request could not be understood. Check the address and try again.",
    )


def server_error(request):
    return error_response(
        request, 500, "public/errors/500.html",
        "Something went wrong",
        "An unexpected error occurred. We have logged it and will look into it.",
    )


class LogServerErrors:
    """Persist tracebacks for uncaught exceptions before Django renders the 500 page."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_exception(self, request, exception):
        record_error(request, 500, exc=exception)
        return None