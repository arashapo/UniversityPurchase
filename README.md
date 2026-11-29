# سامانه درخواست خرید

سامانه تحت وب مدیریت درخواست خرید، ساختار بیمارستان و واحدهای سازمانی، گردش تأیید، امضا، ارجاع کارشناسی، کارپردازی، اعلان‌ها و گزارش‌گیری.

## پیش‌نیازها

- Python سازگار با Django 6
- PostgreSQL
- دسترسی شبکه‌ای به PostgreSQL از رایانه‌ای که برنامه اجرا می‌شود

## راه‌اندازی توسعه در Windows PowerShell

از ریشه پروژه اجرا کنید:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt

$env:DB_NAME = "procurement"
$env:DB_USER = "postgres"
$env:DB_PASSWORD = "رمز PostgreSQL"
$env:DB_HOST = "127.0.0.1"
$env:DB_PORT = "5432"
$env:DJANGO_SECRET_KEY = "یک کلید تصادفی طولانی و محرمانه"
$env:DJANGO_DEBUG = "1"

python manage.py migrate
python manage.py check
python manage.py test
python manage.py runserver
```

ابتدا دیتابیس `procurement` را در PostgreSQL ایجاد کنید. برای اجرای توسعه، سایت در `http://127.0.0.1:8000/ui/` در دسترس است.

## ساخت مدیر کل اولیه

```powershell
python manage.py createsuperuser
```

مدیر ساخته‌شده با این دستور، مدیر کل سامانه است. کد ملی شناسه ورود اوست.

## اجرای تست‌ها

```powershell
python manage.py test
```

تنظیمات تست از SQLite حافظه‌ای استفاده می‌کند؛ اجرای تست‌ها به دیتابیس عملیاتی PostgreSQL وابسته نیست.

## متغیرهای محیطی

| متغیر | کاربرد |
|---|---|
| `DJANGO_SECRET_KEY` | کلید محرمانه Django؛ در همه حالت‌ها الزامی است |
| `DJANGO_DEBUG` | فقط مقدار `1` حالت توسعه را فعال می‌کند؛ پیش‌فرض خاموش |
| `DJANGO_ALLOWED_HOSTS` | فهرست میزبان‌های مجاز با جداکننده کاما؛ در حالت عملیاتی الزامی |
| `DJANGO_CSRF_ORIGINS` | مبدأهای مجاز CSRF با جداکننده کاما، همراه scheme و در صورت نیاز port |
| `DJANGO_HTTPS` | با مقدار `1` کوکی امن، انتقال اجباری HTTPS و HSTS فعال می‌شود |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | تنظیم اتصال PostgreSQL |
| `SESSION_IDLE_MINUTES` | مدت بی‌کاری نشست بر حسب دقیقه؛ پیش‌فرض ۳۰ |
| `APP_HOST`, `APP_PORT` | نشانی و پورت اجرای Waitress؛ پیش‌فرض `0.0.0.0:8000` |
| `APP_THREADS` | تعداد threadهای Waitress؛ پیش‌فرض ۱۶، متناسب با سخت‌افزار و آزمون بار تنظیم شود |
| `DB_CONN_MAX_AGE` | عمر اتصال پایدار PostgreSQL بر حسب ثانیه؛ پیش‌فرض ۶۰ |

## اجرای عملیاتی

در سرور، `DJANGO_DEBUG=0` باشد و متغیرهای زیر را متناسب با شبکه تنظیم کنید:

```powershell
$env:DJANGO_SECRET_KEY = "کلید محرمانه و تصادفی"
$env:DJANGO_DEBUG = "0"
$env:DJANGO_ALLOWED_HOSTS = "localhost,127.0.0.1,IP-سرور"
$env:DJANGO_CSRF_ORIGINS = "http://IP-سرور:8000"
$env:DB_NAME = "procurement"
$env:DB_USER = "postgres"
$env:DB_PASSWORD = "رمز PostgreSQL"

python manage.py migrate
python manage.py check --deploy
python serve.py
```

برای استفاده از HTTPS، برنامه باید پشت یک پراکسی معکوس مورداعتماد قرار بگیرد و `DJANGO_HTTPS=1` تنظیم شود؛ پراکسی باید هدر `X-Forwarded-Proto: https` را خودش تنظیم کند و مقدار ارسالی کاربر را نپذیرد. پورت برنامه را در فایروال فقط برای شبکه‌های موردنیاز باز کنید؛ آن را بدون محافظت در اینترنت منتشر نکنید.

## مسیرهای اصلی

- رابط کاربری: `/ui/`
- API حساب‌ها: `/api/accounts/`
- API ساختار سازمانی: `/api/org/`
- API درخواست‌های خرید: `/api/purchasing/`
- API اعلان‌ها: `/api/notifications/`

## نکات عملیاتی مهم

- فونت وزیرمتن نسخه 33.003 به‌صورت محلی در `web/static/web/fonts/` قرار دارد و در شبکه داخلی به اینترنت وابسته نیست.
- فایل‌های رسانه‌ای در مسیر `media/` نگهداری می‌شوند؛ این مسیر باید در استقرار پایدار و قابل دسترس باشد. فایل‌های آپلودی از مسیر عمومی `/media/` منتشر نمی‌شوند و باید از endpointهای دارای کنترل دسترسی دریافت شوند.
- فایل‌های امضا، ضمائم و لوگوها را همراه پایگاه داده در برنامه پشتیبان‌گیری زیرساختی خود قرار دهید.
- در این مخزن فعلاً فرمان‌های Django برای `backup_db` و `restore_db` یا اپلیکیشن پشتیبان‌گیری وجود ندارد؛ از دستورهای پشتیبان‌گیری ذکرشده در نسخه‌های قدیمی README استفاده نکنید.
- پیش‌فرض ۱۶ thread به معنی تضمین تحمل ۳۰۰ درخواست هم‌زمان نیست؛ ظرفیت واقعی باید با آزمون بار روی سخت‌افزار و PostgreSQL مقصد سنجیده شود.
- پیش از اعمال migration روی سرور عملیاتی، از پایگاه داده و پوشه رسانه‌ها نسخه پشتیبان معتبر تهیه و امکان بازیابی آن را بررسی کنید.
- فایل `.env`، رمز پایگاه داده، کلید Django و فایل‌های رسانه‌ای محرمانه را در Git قرار ندهید.
