"""Cache-Control for API answers that belong to one signed-in user."""


class PrivateApiCacheControlMiddleware:
    """
    An /api/ response to a request that carries credentials (Authorization header or cookies) and that no view gave
    a Cache-Control header gets "private, no-store" and Vary on the credentials. Public views that set their own
    Cache-Control (CMS blocks, sitemap, robots) are left alone.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path.startswith("/api/") and not response.has_header("Cache-Control"):
            if request.META.get("HTTP_AUTHORIZATION") or request.COOKIES:
                response["Cache-Control"] = "private, no-store"
                existing = response.get("Vary", "")
                extra = [h for h in ("Authorization", "Cookie") if h.lower() not in existing.lower()]
                if extra:
                    response["Vary"] = ", ".join(([existing] if existing else []) + extra)
        return response
