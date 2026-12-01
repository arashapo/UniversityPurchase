from django.shortcuts import redirect, render

from organization.models import HospitalRole
from organization.scope import is_general_manager, managed_hospital_ids


def appearance_page(request):
    """صفحهٔ «تغییرات صفحه»: فقط مدیر کل؛ برای بقیه به صفحهٔ اصلی برمی‌گردد."""
    u = request.user
    if not (u.is_authenticated and u.is_active and is_general_manager(u)):
        return redirect("/ui/")
    return render(request, "web/admin_appearance.html")


def audit_log_page(request):
    """صفحهٔ «گزارش فعالیت‌ها»: فقط مدیر کل؛ برای بقیه به صفحهٔ اصلی برمی‌گردد."""
    u = request.user
    if not (u.is_authenticated and u.is_active and is_general_manager(u)):
        return redirect("/ui/")
    return render(request, "web/admin_audit.html")



def print_template_page(request):
    """قالب چاپ فقط برای مدیر کل، مدیر محلی و کارپرداز فعال همان بیمارستان."""
    user = request.user
    if not user.is_authenticated:
        return redirect("/ui/login/")
    if (
        not user.is_active
        or user.manually_locked
        or user.is_login_locked()
        or user.must_change_password
        or (not is_general_manager(user) and user.approval_status != user.ApprovalStatus.APPROVED)
    ):
        return redirect("/ui/")
    allowed = (
        is_general_manager(user)
        or bool(managed_hospital_ids(user))
        or HospitalRole.objects.filter(
            user=user,
            hospital_id=user.hospital_id,
            role=HospitalRole.Role.PROCUREMENT_AGENT,
            is_active=True,
        ).exists()
    )
    if not allowed:
        return redirect("/ui/")
    return render(request, "web/print_template.html")


def monitoring_page(request):
    """صفحه پایش سلامت سامانه فقط برای مدیر اصلی واقعی."""
    user = request.user
    if not user.is_authenticated:
        return redirect("/ui/login/")
    if (
        not user.is_active
        or not user.is_superuser
        or user.manually_locked
        or user.is_login_locked()
        or user.must_change_password
    ):
        return redirect("/ui/")
    return render(request, "web/admin_monitoring.html")



def backup_page(request):
    """پنل پشتیبان‌گیری و بازیابی فقط برای مدیر اصلی واقعی."""
    user = request.user
    if not user.is_authenticated:
        return redirect("/ui/login/")
    if (
        not user.is_active
        or not user.is_superuser
        or user.manually_locked
        or user.is_login_locked()
        or user.must_change_password
    ):
        return redirect("/ui/")
    return render(request, "web/admin_backups.html")
