from django.conf import settings
from django.urls import include, path

urlpatterns = [
    path("", include("shops.urls")),
]

if not settings.CUSTOMER_MODE:
    from shops.admin import admin_site

    urlpatterns.append(path("admin/", admin_site.urls))
