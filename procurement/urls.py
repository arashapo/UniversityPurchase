from django.urls import include, path
from django.views.generic import RedirectView
from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path("", RedirectView.as_view(url="/ui/")),
    path("ui/", include("web.urls")),
    path("api/accounts/", include("accounts.urls")),
    path("api/org/", include("organization.urls")),
    path("api/purchasing/", include("purchasing.urls")),
    path("api/notifications/", include("notifications.urls")),
]

# در حالت توسعه و شبکه محلی، فایل‌های استاتیک و media را serve کن
if settings.DEBUG:
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT if hasattr(settings, "STATIC_ROOT") else None)
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
