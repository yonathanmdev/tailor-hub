from django.conf import settings
from django.contrib.auth.middleware import LoginRequiredMiddleware
from django.contrib.auth.views import redirect_to_login
from django.http import HttpResponsePermanentRedirect
from django.middleware.locale import LocaleMiddleware
from django.urls import reverse
from django.utils import translation
from django.utils.cache import add_never_cache_headers


class ShopLocaleMiddleware(LocaleMiddleware):
    """Start shops in Amharic and honor the language switch, even on English browsers."""

    def process_request(self, request):
        if not settings.CUSTOMER_MODE and request.path_info.startswith(reverse("admin:index")):
            language = "en"
        else:
            language = request.COOKIES.get(settings.LANGUAGE_COOKIE_NAME)
            if language not in dict(settings.LANGUAGES):
                language = settings.LANGUAGE_CODE
        translation.activate(language)
        request.LANGUAGE_CODE = translation.get_language()


class AccountLoginMiddleware(LoginRequiredMiddleware):
    """Direct signed-out visitors to the right login, even on a bookmarked edit page."""

    def handle_no_permission(self, request, view_func):
        if request.resolver_match.namespace == "admin":
            return redirect_to_login(request.get_full_path(), reverse("admin:login"))
        return super().handle_no_permission(request, view_func)


def canonical_host(get_response):
    """Preserve bookmarks when visitors use the original domain."""
    def middleware(request):
        # Keep existing form submissions and the signed deployment POST on their original host.
        if (request.method in {"GET", "HEAD"}
                and request.get_host().split(":")[0].lower() == "tailorhub.ltbdev.com"):
            return HttpResponsePermanentRedirect("https://mekes.ltbdev.com" + request.get_full_path())
        return get_response(request)

    return middleware


def private_pages(get_response):
    """Keep account pages out of shared caches and assets on this server."""
    def middleware(request):
        response = get_response(request)
        add_never_cache_headers(response)
        response["Content-Security-Policy"] = (
            "default-src 'self'; base-uri 'none'; object-src 'none'; "
            "form-action 'self'; frame-ancestors 'none'"
        )
        return response

    return middleware
