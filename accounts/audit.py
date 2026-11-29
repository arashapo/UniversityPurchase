"""
ثبت فعالیت‌های حساس (ورود، تغییر رمز، تأیید/رد/حذف کاربر، ضمائم، تنظیمات ظاهری و غیره).
فراخوانی این تابع هیچ‌وقت نباید کار اصلی را متوقف کند؛ اگر ثبت لاگ با خطا مواجه شود، نادیده گرفته می‌شود.
"""
from .models import AuditLog


def log_action(user, action, detail="", request=None):
    ip = ""
    if request is not None:
        ip = request.META.get("HTTP_X_FORWARDED_FOR", "") or request.META.get("REMOTE_ADDR", "") or ""
        ip = ip.split(",")[0].strip()[:64]
    try:
        AuditLog.objects.create(
            user=user if (user and getattr(user, "pk", None)) else None,
            action=action[:40],
            detail=(detail or "")[:500],
            ip=ip,
        )
    except Exception:
        pass
