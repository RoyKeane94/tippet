from django.utils.cache import add_never_cache_headers


class PrivateResponses:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path.startswith(("/account/", "/manage/", "/admin/")):
            add_never_cache_headers(response)
            response["X-Robots-Tag"] = "noindex"
        return response
