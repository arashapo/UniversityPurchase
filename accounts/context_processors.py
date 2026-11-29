from .models import SiteSettings


def site_appearance(request):
    """تم و تصویر پس‌زمینهٔ صفحهٔ ورود را به همهٔ قالب‌ها می‌دهد."""
    try:
        s = SiteSettings.objects.filter(pk=1).first()
    except Exception:  # قبل از migrate جدول وجود ندارد
        s = None
    theme = s.theme if s else "light"
    bg = ""
    if s and s.login_background:
        bg = f"/api/accounts/site-settings/background/?v={int(s.updated_at.timestamp())}"
    return {"SITE_THEME": theme, "SITE_BG": bg}
