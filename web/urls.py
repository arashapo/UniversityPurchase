from django.urls import path
from django.views.generic import TemplateView

from .views import appearance_page, audit_log_page, backup_page, monitoring_page, print_template_page

urlpatterns = [
    path("login/", TemplateView.as_view(template_name="web/login.html")),
    path("register/", TemplateView.as_view(template_name="web/register.html")),
    path("", TemplateView.as_view(template_name="web/dashboard.html")),
    path("requests/new/", TemplateView.as_view(template_name="web/request_new.html")),
    path("requests/view/", TemplateView.as_view(template_name="web/request_view.html")),
    path("reports/", TemplateView.as_view(template_name="web/reports.html")),
    path("print-template/", print_template_page),
    path("signature/", TemplateView.as_view(template_name="web/signature.html")),
    path("change-password/", TemplateView.as_view(template_name="web/change_password.html")),
    path("notifications/", TemplateView.as_view(template_name="web/notifications.html")),
    path("admin/users/", TemplateView.as_view(template_name="web/admin_users.html")),
    path("admin/chain/", TemplateView.as_view(template_name="web/admin_chain.html")),
    path("admin/appearance/", appearance_page),
    path("admin/audit/", audit_log_page),
    path("admin/monitoring/", monitoring_page),
    path("admin/backups/", backup_page),
    path("admin/org/", TemplateView.as_view(template_name="web/admin_org.html")),
]
