from django.utils.cache import patch_vary_headers

PRIVATE_PREFIXES = ("/manage/", "/accounts/", "/me/", "/api/")
PRIVATE_SEGMENTS = ("/library/", "/favorites/", "/composer/", "/clipboard/", "/new/", "/import/", "/account/",
                    "/manage/", "/edit/", "/jobs/")


class SecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
        )
        response.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        return response


def is_private_path(path):
    if path.startswith(PRIVATE_PREFIXES):
        return True
    return any(seg in path for seg in PRIVATE_SEGMENTS)


class PrivateCacheMiddleware:
    """Private/personal responses: private, no-store. Public HTML that can be withdrawn: no shared caching.

    Static files are served (and cached) by WhiteNoise before this runs.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path.startswith("/static/"):
            return response
        patch_vary_headers(response, ("HX-Request", "Cookie"))
        user = getattr(request, "user", None)
        session = getattr(request, "session", None)
        sensitive = (
            getattr(response, "prthub_private", False)
            or is_private_path(request.path)
            or (user is not None and user.is_authenticated)
            or (session is not None and bool(session.get("composer_draft_id")))
        )
        if sensitive:
            response["Cache-Control"] = "private, no-store, max-age=0"
            response["Pragma"] = "no-cache"
        elif "Cache-Control" not in response:
            # withdrawable public pages bypass shared caches until synchronous invalidation is verified
            response["Cache-Control"] = "no-cache, max-age=0, must-revalidate"
        return response


def mark_private(response):
    response.prthub_private = True
    return response
