"""Admin-only language switch (English / Arabic with RTL).

Django's LocaleMiddleware would change the language of every API response too, so this middleware applies the
visitor's language choice (cookie or Accept-Language) only on /admin/ pages. Everything else keeps the default.
"""
from django.utils import translation


class AdminLocaleMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path.startswith("/admin/"):
            return self.get_response(request)
        language = translation.get_language_from_request(request)
        translation.activate(language)
        request.LANGUAGE_CODE = translation.get_language()
        try:
            response = self.get_response(request)
            response.headers.setdefault("Content-Language", translation.get_language())
            return response
        finally:
            translation.deactivate()
