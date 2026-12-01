from django.urls import path
from rest_framework.routers import SimpleRouter

from .backup_views import BackupCreateView, BackupListView, BackupRestoreView, BackupUploadView
from .views import (
    AuditLogView,
    ChangePasswordView,
    OnlineUsersView,
    LoginView,
    CaptchaView,
    ForgotPasswordView,
    LogoutView,
    PublicOrgView,
    MeView,
    RegisterView,
    SignatureView,
    SiteBackgroundView,
    SiteSettingsView,
    UserManagementViewSet,
)

router = SimpleRouter()
router.register("users", UserManagementViewSet, basename="user")

urlpatterns = [
    path("register/", RegisterView.as_view()),
    path("public-org/", PublicOrgView.as_view()),
    path("forgot-password/", ForgotPasswordView.as_view()),
    path("captcha/", CaptchaView.as_view()),
    path("login/", LoginView.as_view()),
    path("logout/", LogoutView.as_view()),
    path("me/", MeView.as_view()),
    path("me/signature/", SignatureView.as_view()),
    path("site-settings/", SiteSettingsView.as_view()),
    path("site-settings/background/", SiteBackgroundView.as_view()),
    path("change-password/", ChangePasswordView.as_view()),
    path("audit-log/", AuditLogView.as_view()),
    path("backups/", BackupListView.as_view()),
    path("backups/create/", BackupCreateView.as_view()),
    path("backups/upload/", BackupUploadView.as_view()),
    path("backups/restore/", BackupRestoreView.as_view()),
    path("online-users/", OnlineUsersView.as_view()),
] + router.urls
