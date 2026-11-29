"""
قفل زمانی سامانه: از تاریخ تعیین‌شده، همهٔ صفحات بسته می‌شوند و فقط با وارد کردن
کد فعال‌سازی (که با دستور manage.py set_app_lock تنظیم شده) دوباره باز می‌شوند.
کد به‌صورت متن ساده هیچ‌کجای کد یا دیتابیس ذخیره نمی‌شود، فقط هش آن.

این یک قفل ساده برای جلوگیری از استفادهٔ بدون اجازه است، نه یک سامانهٔ امنیتی کامل:
بعد از چند تلاش ناموفق پیاپی، امکان تلاش مجدد ۱۵ دقیقه مسدود می‌شود.
"""
from django.contrib.auth.hashers import check_password
from django.http import HttpResponse
from django.utils import timezone

from .audit import log_action
from .models import SiteSettings

UNLOCK_PATH = "/ui/locked/unlock/"
MAX_ATTEMPTS = 5
BLOCK_MINUTES = 15

_PAGE = """<!doctype html><html lang="fa" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>سامانه غیرفعال است</title>
<style>
body{{font-family:system-ui,sans-serif;background:#0E151C;color:#E6EDF3;display:flex;
  align-items:center;justify-content:center;min-height:100vh;margin:0;padding:16px}}
.box{{background:#17212B;padding:32px;border-radius:16px;max-width:360px;width:100%;
  box-shadow:0 12px 40px rgba(0,0,0,.4)}}
h2{{margin:0 0 8px}}
p{{color:#93A4B3;line-height:1.8}}
input{{width:100%;padding:10px 12px;border-radius:8px;border:1px solid #2A3947;
  background:#101A23;color:#fff;margin:10px 0;box-sizing:border-box;font-size:14px}}
button{{width:100%;padding:10px;border-radius:8px;border:0;background:#14B8A6;color:#fff;
  font-weight:700;cursor:pointer;font-size:14px}}
.err{{color:#F87171;margin-top:8px;font-size:13px}}
</style></head><body><div class="box">
<h2>سامانه موقتاً غیرفعال است</h2>
<p>برای ادامهٔ استفاده، کد فعال‌سازی را وارد کنید.</p>
<form method="post" action="{unlock_path}">
<input type="hidden" name="csrfmiddlewaretoken" value="{token}">
<input type="password" name="code" placeholder="کد فعال‌سازی" autofocus>
<button type="submit">باز کردن</button>
</form>{error}
</div></body></html>"""


class AppLockMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        s = SiteSettings.load()
        is_locked = bool(s.lock_date) and timezone.now() >= s.lock_date and not s.unlocked_at
        if not is_locked:
            return self.get_response(request)

        if request.path == UNLOCK_PATH and request.method == "POST":
            return self._handle_unlock(request, s)
        return self._lock_page(request)

    def _handle_unlock(self, request, s):
        if s.unlock_fail_until and timezone.now() < s.unlock_fail_until:
            remaining = int((s.unlock_fail_until - timezone.now()).total_seconds() // 60) + 1
            return self._lock_page(request, error=f"تعداد تلاش بیش از حد مجاز بود. {remaining} دقیقهٔ دیگر دوباره تلاش کنید.")

        code = request.POST.get("code", "")
        if s.unlock_code_hash and check_password(code, s.unlock_code_hash):
            s.unlocked_at = timezone.now()
            s.unlock_fail_count = 0
            s.unlock_fail_until = None
            s.save(update_fields=["unlocked_at", "unlock_fail_count", "unlock_fail_until"])
            log_action(None, "app_unlock_success", "", request)
            return HttpResponse(
                '<meta charset="utf-8"><script>location.href="/ui/"</script>'
                'سامانه باز شد، در حال انتقال…'
            )

        s.unlock_fail_count += 1
        if s.unlock_fail_count >= MAX_ATTEMPTS:
            s.unlock_fail_until = timezone.now() + timezone.timedelta(minutes=BLOCK_MINUTES)
            s.unlock_fail_count = 0
            s.save(update_fields=["unlock_fail_count", "unlock_fail_until"])
            log_action(None, "app_unlock_failed", "مسدود به دلیل تلاش زیاد", request)
            return self._lock_page(request, error=f"تعداد تلاش بیش از حد مجاز بود. {BLOCK_MINUTES} دقیقهٔ دیگر دوباره تلاش کنید.")
        s.save(update_fields=["unlock_fail_count"])
        log_action(None, "app_unlock_failed", "", request)
        return self._lock_page(request, error="کد وارد شده صحیح نیست.")

    def _lock_page(self, request, error=None):
        from django.middleware.csrf import get_token
        token = get_token(request)
        error_html = f'<div class="err">{error}</div>' if error else ""
        html = _PAGE.format(unlock_path=UNLOCK_PATH, token=token, error=error_html)
        return HttpResponse(html, status=503)
