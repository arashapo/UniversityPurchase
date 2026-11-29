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

# در حالت توسعه فقط فایل‌های استاتیک عمومی serve می‌شوند.
# فایل‌های media شامل امضاها و ضمائم هستند و باید فقط از endpointهای کنترل‌شده عبور کنند.
if settings.DEBUG:
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
