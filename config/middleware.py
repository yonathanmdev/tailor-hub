from django.conf import settings
from django.contrib.auth.middleware import LoginRequiredMiddleware
from django.contrib.auth.views import redirect_to_login
from django.middleware.locale import LocaleMiddleware
from django.urls import reverse
from django.utils import translation
from django.utils.cache import add_never_cache_headers


class ShopLocaleMiddleware(LocaleMiddleware):
    """Use the browser's shop language everywhere except the English admin site."""

    def process_request(self, request):
        if not settings.CUSTOMER_MODE and request.path_info.startswith(reverse("admin:index")):
            translation.activate("en")
            request.LANGUAGE_CODE = "en"
        else:
            super().process_request(request)


class AccountLoginMiddleware(LoginRequiredMiddleware):
    """Direct signed-out visitors to the right login, even on a bookmarked edit page."""

    def handle_no_permission(self, request, view_func):
        if request.resolver_match.namespace == "admin":
            return redirect_to_login(request.get_full_path(), reverse("admin:login"))
        return super().handle_no_permission(request, view_func)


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
