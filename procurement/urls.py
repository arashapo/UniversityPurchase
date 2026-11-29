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

# در حالت توسعه فقط staticfiles عمومی serve می‌شوند؛ media خصوصی عمداً route عمومی ندارد.
if settings.DEBUG:
    from django.contrib.staticfiles.urls import staticfiles_urlpatterns
    urlpatterns += staticfiles_urlpatterns()
