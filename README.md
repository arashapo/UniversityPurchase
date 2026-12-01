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
.\run_full_check.ps1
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
.\run_full_check.ps1
```

این اسکریپت کدها را کامپایل می‌کند، بررسی Django و نبود migration جاافتاده را اجرا می‌کند و سپس همهٔ تست‌ها را با `procurement.test_settings` اجرا می‌کند. تست‌ها از SQLite حافظه‌ای و پوشهٔ جداگانهٔ `test_media` استفاده می‌کنند؛ به دیتابیس عملیاتی و فایل‌های واقعی `media` دست نمی‌زنند. برای اجرای دستی تست‌ها نیز ابتدا `$env:DJANGO_SETTINGS_MODULE = "procurement.test_settings"` را تنظیم کنید.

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
| `BACKUP_DIR` | مسیر نسخه‌های پشتیبان؛ پیش‌فرض `backups_data` کنار پروژه |
| `BACKUP_UPLOAD_MAX_BYTES` | سقف حجم فایل پشتیبان قابل بارگذاری از پنل مدیر اصلی؛ پیش‌فرض ۱ گیگابایت |
| `BACKUP_OFFSITE_DIR` | مسیر اختیاری دیسک دوم برای کپی رمزگذاری‌شده هر نسخه پشتیبان |
| `BACKUP_ENCRYPTION_KEY` | کلید Base64 با ۳۲ بایت برای AES-256-GCM؛ اسکریپت زمان‌بندی آن را تولید می‌کند |
| `PG_BIN` | مسیر پوشه `bin` نصب PostgreSQL، در صورت نبودن ابزارها در PATH |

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
- پنل پشتیبان‌گیری و بازیابی مدیر اصلی: `/ui/admin/backups/`

## نکات عملیاتی مهم

- فونت وزیرمتن نسخه 33.003 به‌صورت محلی در `web/static/web/fonts/` قرار دارد و در شبکه داخلی به اینترنت وابسته نیست.
- فایل‌های رسانه‌ای در مسیر `media/` نگهداری می‌شوند؛ این مسیر باید در استقرار پایدار و قابل دسترس باشد. فایل‌های آپلودی از مسیر عمومی `/media/` منتشر نمی‌شوند و باید از endpointهای دارای کنترل دسترسی دریافت شوند.
- فرمان پشتیبان‌گیری خودکار، فایل‌های امضا، ضمائم و لوگوها را همراه پایگاه داده ذخیره می‌کند.
- فرمان‌های `backup_db` و `restore_backup` برای پشتیبان‌گیری رمزگذاری‌شده و بازیابی در دسترس‌اند؛ جزئیات زمان‌بندی و اجرا در بخش پشتیبان‌گیری و بازیابی آمده است.
- پیش‌فرض ۱۶ thread به معنی تضمین تحمل ۳۰۰ درخواست هم‌زمان نیست؛ ظرفیت واقعی باید با آزمون بار روی سخت‌افزار و PostgreSQL مقصد سنجیده شود.
- پیش از اعمال migration روی سرور عملیاتی، از پایگاه داده و پوشه رسانه‌ها نسخه پشتیبان معتبر تهیه و امکان بازیابی آن را بررسی کنید.
- فایل `.env`، رمز پایگاه داده، کلید Django و فایل‌های رسانه‌ای محرمانه را در Git قرار ندهید.

## پشتیبان‌گیری و بازیابی

- نسخهٔ پشتیبان روزانه شامل dump پایگاه PostgreSQL و تمام فایل‌های `MEDIA_ROOT` است.
- آرشیو با AES-256-GCM رمزگذاری می‌شود. کلید ۳۲ بایتی از متغیر محیطی `BACKUP_ENCRYPTION_KEY` خوانده می‌شود و داخل فایل پشتیبان یا Git ذخیره نمی‌شود.
- نسخه‌ها به‌صورت پیش‌فرض ۳۰ روز نگهداری می‌شوند؛ پاک‌سازی نسخه‌های قدیمی فقط پس از تهیهٔ موفق پشتیبان انجام می‌شود. در صورت تنظیم `BACKUP_OFFSITE_DIR`، فایل رمزگذاری‌شده به دیسک دوم نیز کپی می‌شود و پاک‌سازی ۳۰روزه در هر دو مسیر انجام می‌گیرد.
- برای زمان‌بندی روزانه در Windows PowerShell با دسترسی Administrator:
  ```powershell
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\install_daily_backup.ps1 -Time "02:00"
  ```
  ساعت قابل تغییر و بر اساس ساعت محلی سرور است. رایانه و سرویس PostgreSQL باید در زمان اجرا روشن باشند. برای بررسی وضعیت زمان‌بندی از `Get-ScheduledTask -TaskName "UniversityPurchase-DailyBackup"` و برای اجرای آزمایشی از `Start-ScheduledTask -TaskName "UniversityPurchase-DailyBackup"` استفاده کنید.
- برای اجرای دستی پشتیبان‌گیری، پس از ورود مجدد به Windows (تا متغیرهای کاربر بارگذاری شوند) از مسیر پروژه اجرا کنید:
  ```powershell
  $env:BACKUP_DIR = "C:\ProgramData\UniversityPurchase\Backups"
  .\.venv\Scripts\python.exe manage.py backup_db
  ```
- مدیر اصلی می‌تواند از پنل `/ui/admin/backups/` پشتیبان تازه بسازد، فایل `.upbk` را بارگذاری کند و پس از بررسی رمزنگاری و تعلق آن به پایگاه داده، بازیابی را تأیید کند. هنگام بازیابی، برنامه درخواست‌های جدید را موقتاً با پاسخ 503 متوقف می‌کند، درخواست‌های در حال اجرا را تخلیه می‌کند و سپس دیتابیس و فایل‌های رسانه‌ای را جایگزین می‌کند. این قفل درون‌پردازه‌ای است و برای اجرای فعلی Waitress تک‌پردازه طراحی شده؛ در استقرار چندپردازه‌ای یا چندسروری، بازیابی از پنل را تا پیاده‌سازی قفل مشترک غیرفعال نگه دارید.
- اجرای دستی فرمان بازیابی همچنان باید پس از توقف سرویس وب انجام شود. نام فایل به‌صورت خودکار در `BACKUP_DIR` و `BACKUP_OFFSITE_DIR` جست‌وجو می‌شود؛ می‌توانید مسیر کامل فایل را نیز بدهید. بازیابی، دیتابیس و فایل‌های رسانه‌ای فعلی را جایگزین می‌کند و فقط با تأیید صریح اجرا می‌شود:
  ```powershell
  $env:BACKUP_DIR = "C:\ProgramData\UniversityPurchase\Backups"
  .\.venv\Scripts\python.exe manage.py restore_backup "UniversityPurchase_YYYYMMDD_HHMMSS_ffffff.upbk" --confirm
  ```
- برای نگهداری روی دیسک دوم، مقدار `BACKUP_OFFSITE_DIR` را در `config.env` به مسیر محلی دیسک دوم (مثلاً `D:\UniversityPurchase-Backups`) تنظیم کنید. کلید رمزگذاری را جدا از سرور و پوشه‌های پشتیبان در محل امن نگهداری کنید؛ در صورت گم‌شدن کلید، فایل‌ها بازیابی‌پذیر نیستند.
- ابزارهای `pg_dump` و `pg_restore` باید در PATH باشند یا مسیر PostgreSQL bin در `PG_BIN` تنظیم شود. اسکریپت زمان‌بندی تنظیمات برنامه را از `.env` یا `config.env` نیز می‌خواند.


## ساخت نسخه Portable ویندوز

برای ساخت پوشهٔ قابل‌انتقال، ابتدا وابستگی‌های ساخت را در محیط مجازی نصب کنید:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
powershell -NoProfile -ExecutionPolicy Bypass -File .\packaging\portable\BUILD-PORTABLE.ps1
```

خروجی در `dist/Portable/` ساخته می‌شود. فایل `Start-Portable.bat` را برای اجرای برنامه به کار ببرید. تنظیمات خصوصی در اولین اجرا در `config/config.env` ایجاد می‌شوند و داده‌های قابل‌تغییر در `data/` قرار می‌گیرند.

**مهم:** بستهٔ Portable شامل سرور PostgreSQL یا پایگاه دادهٔ بیمارستان نیست. PostgreSQL باید جداگانه نصب و اجرا شود یا برنامه به یک سرور PostgreSQL قابل‌دسترسی متصل شود. پیش از بهره‌برداری روی رایانهٔ دیگر، اتصال پایگاه داده، دسترسی شبکه، پشتیبان‌گیری و بازیابی باید در محیط آزمایشی بررسی شوند. جزئیات در `packaging/portable/PORTABLE-README.txt` آمده است.
