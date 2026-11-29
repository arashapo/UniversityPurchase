# procurement - مرحلهٔ ۱ (ساختار سازمانی و Membership API)

## راه‌اندازی در PowerShell (ویندوز ۱۱)
```
cd "D:\main po\drkhast kharid 01\v2"
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

$env:DB_NAME="procurement"
$env:DB_USER="postgres"
$env:DB_PASSWORD="رمز-پستگرس-شما"
$env:DB_HOST="localhost"
$env:DB_PORT="5432"
$env:DJANGO_SECRET_KEY="یک-رشتهٔ-طولانی-تصادفی"
$env:DJANGO_DEBUG="1"

python manage.py makemigrations accounts organization
python manage.py migrate
python manage.py test organization
```
دیتابیس `procurement` را قبل از migrate در PostgreSQL بسازید (`CREATE DATABASE procurement;`).

## ساخت مدیر کل اولیه
```
python manage.py createsuperuser
```
کد ملی را به‌عنوان نام کاربری وارد کنید. کاربری که با این دستور ساخته می‌شود، مدیر کل است.

## نکته
ورود با کد ملی و رمز (Login) در مرحلهٔ ۲ اضافه می‌شود. تا آن موقع تست‌ها با force_authenticate کار می‌کنند.

## مرحلهٔ ۲ (ثبت‌نام، ورود، امنیت حساب)
پس از اکسترکت کردن این فایل‌ها در پوشهٔ پروژه، این دستورها را بزنید:
```
python manage.py makemigrations accounts
python manage.py migrate
python manage.py test organization accounts
```

## مرحلهٔ ۴ (درخواست خرید)
```
python manage.py makemigrations purchasing
python manage.py migrate
python manage.py test organization accounts purchasing
```

## مرحلهٔ ۵ (گردش تأیید، امضا، ارجاع، بازگشت)
```
python manage.py makemigrations accounts purchasing
python manage.py migrate
python manage.py test organization accounts purchasing
```

## مرحلهٔ ۶ (قالب چاپ و نسخه‌های چاپی)
```
python manage.py makemigrations purchasing
python manage.py migrate
python manage.py test organization accounts purchasing
```

## مرحلهٔ ۷ (کارپردازی)
```
python manage.py makemigrations purchasing
python manage.py migrate
python manage.py test organization accounts purchasing
```

## مرحلهٔ ۸ (گزارش‌ها و خروجی Excel)
```
pip install -r requirements.txt
python manage.py test organization accounts purchasing
```

## مرحلهٔ ۹ (رابط کاربری)
آدرس اصلی: `http://localhost:8000/ui/`
```
python manage.py runserver
```

## پشتیبان‌گیری و بازیابی
پشتیبان روزانه (هر روز ساعت ۲ بامداد) را با Task Scheduler ویندوز تنظیم کنید. ابتدا فایل `backup.bat` را در پوشهٔ پروژه بسازید با این محتوا:
```
"D:\main po\drkhast kharid 01\v11\.venv\Scripts\python.exe" "D:\main po\drkhast kharid 01\v11\manage.py" backup_db
```
سپس این دستور را در PowerShell بزنید:
```
schtasks /Create /SC DAILY /ST 02:00 /TN ProcurementBackup /TR "D:\main po\drkhast kharid 01\v11\backup.bat"
```
کلید رمزگشایی را حتماً جای امن نگه دارید (فایل `backups\backup.key` یا متغیر BACKUP_KEY). بدون کلید، پشتیبان‌ها قابل بازیابی نیستند.

بازیابی از یک نسخه (اطلاعات فعلی جایگزین می‌شود و قبلش نسخهٔ احتیاطی گرفته می‌شود):
```
python manage.py restore_db "backups\backup-20261114-020000.enc" --yes
```
پشتیبان دستی:
```
python manage.py backup_db
```

## پنل مدیر محلی
- `/ui/admin/users/`: تأیید یا رد ثبت‌نام، قفل و بازیابی رمز، غیرفعال‌سازی
- `/ui/admin/chain/`: تعریف گردش تأیید (حداقل ۶ مرحله)
- `/ui/admin/org/`: واحدها، عضویت کاربران و (فقط مدیر کل) بیمارستان و مدیران محلی

## اعلان‌ها
```
python manage.py makemigrations notifications
python manage.py migrate
python manage.py test organization accounts purchasing web backups notifications
```

## استقرار روی سرور (ویندوز ۱۱)
۱. متغیرهای دائمی را یک بار تنظیم کنید (PowerShell را بعد از آن ببندید و دوباره باز کنید):
```
setx DJANGO_SECRET_KEY "یک-رشتهٔ-بلند-و-تصادفی"
setx DB_PASSWORD "رمز-پستگرس"
setx DJANGO_ALLOWED_HOSTS "127.0.0.1,localhost,IP-سرور"
setx DJANGO_CSRF_ORIGINS "http://IP-سرور:8000"
setx DB_NAME "procurement"
setx DB_USER "postgres"
setx BACKUP_KEY "کلید-پشتیبان-را-در-جای-امن-کپی-کنید"
```
۲. بررسی امنیت برنامه:
```
python manage.py check --deploy
```
۳. اجرای عملیاتی:
```
start_server.bat
```
۴. برای اجرای خودکار بعد از روشن شدن سرور (PowerShell با دسترسی Administrator):
```
schtasks /Create /SC ONSTART /TN ProcurementServer /TR "D:\main po\drkhast kharid 01\v11\start_server.bat" /RL HIGHEST
```
۵. در فایروال ویندوز پورت ۸۰۰۰ را فقط برای شبکهٔ داخلی دانشگاه باز کنید. اینترنت نباید به آن دسترسی داشته باشد.

## تغییرات صفحه (تم و پس‌زمینهٔ ورود) و حذف کاربر
مدل جدید `SiteSettings` اضافه شده؛ قبل از اجرا این دو دستور را بزنید:
```
python manage.py makemigrations accounts
python manage.py migrate
```
صفحهٔ `/ui/admin/appearance/` فقط برای مدیر کل است.

## ضمائم درخواست، گزارش فعالیت‌ها و سخت‌سازی امنیتی
مدل‌های جدید اضافه شده‌اند (AuditLog در accounts، PurchaseAttachment در purchasing)؛
قبل از اجرا:
```
python manage.py makemigrations accounts purchasing
python manage.py migrate
```
- `/ui/admin/audit/`: گزارش فعالیت‌ها، فقط برای مدیر کل.
- نشست کاربران بعد از مدت بی‌کاری (پیش‌فرض ۳۰ دقیقه، قابل تغییر با `SESSION_IDLE_MINUTES`) خودکار قطع می‌شود.
