from django.shortcuts import redirect, render

from organization.scope import is_general_manager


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
