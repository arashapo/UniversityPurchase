import os
import socket
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# SECRET_KEY از متغیر محیطی خوانده می‌شود و در همه حالت‌ها الزامی است.
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    raise RuntimeError("متغیر DJANGO_SECRET_KEY باید تنظیم شود.")

# DEBUG: پیش‌فرض False؛ فعال‌شدن فقط با تنظیم صریح DJANGO_DEBUG=1 امکان‌پذیر است.
DEBUG = os.environ.get("DJANGO_DEBUG", "0") == "1"

# --- دسترسی شبکه محلی (LAN) برای مرورگر موبایل ---
# پیش‌فرض: localhost، 127.0.0.1 و IP ماشین به صورت خودکار.
def _local_ips():
    ips = {"localhost", "127.0.0.1", "0.0.0.0"}
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ips.add(s.getsockname()[0])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None):
            ip = info[4][0]
            if ":" not in ip:
                ips.add(ip)
    except Exception:
        pass
    return ips

_env_hosts = [h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "").split(",") if h.strip()]
if _env_hosts:
    ALLOWED_HOSTS = _env_hosts
elif DEBUG:
    # در حالت توسعه، IPهای محلی برای آزمایش از دستگاه‌های شبکه مجازند.
    ALLOWED_HOSTS = sorted(_local_ips())
else:
    # در حالت عملیاتی ["*"] ممنوع است. DJANGO_ALLOWED_HOSTS الزامی است.
    raise RuntimeError("در حالت عملیاتی باید DJANGO_ALLOWED_HOSTS تنظیم شود.")

_env_csrf = [o for o in os.environ.get("DJANGO_CSRF_ORIGINS", "").split(",") if o.strip()]
if _env_csrf:
    CSRF_TRUSTED_ORIGINS = [o.strip() for o in _env_csrf]
elif DEBUG:
    CSRF_TRUSTED_ORIGINS = []
    for ip in _local_ips():
        CSRF_TRUSTED_ORIGINS.append(f"http://{ip}:8000")
        CSRF_TRUSTED_ORIGINS.append(f"http://{ip}")
    CSRF_TRUSTED_ORIGINS = list(set(CSRF_TRUSTED_ORIGINS))
else:
    CSRF_TRUSTED_ORIGINS = []

# در حالت عملیاتی، DJANGO_SECRET_KEY باید تنظیم و معتبر باشد.
if not DEBUG and (not SECRET_KEY or SECRET_KEY == "dev-only-change-me"):
    raise RuntimeError("در حالت عملیاتی باید DJANGO_SECRET_KEY تنظیم و معتبر باشد.")

if os.environ.get("DJANGO_HTTPS", "0") == "1":
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    # پراکسی مورداعتماد باید X-Forwarded-Proto را تنظیم و مقدار ارسالی کاربر را حذف کند.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# --- قطع خودکار نشست بعد از بی‌کاری ---
SESSION_COOKIE_AGE = int(os.environ.get("SESSION_IDLE_MINUTES", "30")) * 60
SESSION_SAVE_EVERY_REQUEST = True
SESSION_EXPIRE_AT_BROWSER_CLOSE = False

# کوکی نشست HttpOnly است؛ کوکی CSRF نباید HttpOnly باشد چون کد جاوااسکریپت
# توکن را از روی آن می‌خواند و در هدر X-CSRFToken می‌فرستد.
CSRF_COOKIE_HTTPONLY = False
SESSION_COOKIE_HTTPONLY = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.staticfiles",
    "rest_framework",
    "accounts",
    "organization",
    "purchasing",
    "web",
    "notifications",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "accounts.maintenance_middleware.MaintenanceMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "accounts.activity_middleware.TrackLastSeenMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "accounts.lock_middleware.AppLockMiddleware",
]

ROOT_URLCONF = "procurement.urls"
WSGI_APPLICATION = "procurement.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": ["accounts.context_processors.site_appearance"]},
    }
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("DB_NAME", "procurement"),
        "USER": os.environ.get("DB_USER", "postgres"),
        "PASSWORD": os.environ.get("DB_PASSWORD", ""),
        "HOST": os.environ.get("DB_HOST", "localhost"),
        "PORT": os.environ.get("DB_PORT", "5432"),
        "CONN_MAX_AGE": int(os.environ.get("DB_CONN_MAX_AGE", "60")),
        "CONN_HEALTH_CHECKS": True,
    }
}

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
]

LANGUAGE_CODE = "fa"
TIME_ZONE = "UTC"  # ذخیره به UTC؛ نمایش شمسی در مراحل بعد
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
# In Portable mode, generated static assets live beside the portable data,
# not inside PyInstaller's temporary/internal application directory.
STATIC_ROOT = Path(os.environ.get("APP_STATIC_ROOT", BASE_DIR / "staticfiles"))
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["accounts.permissions.IsApprovedActiveUser"],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 50,
    "DEFAULT_THROTTLE_RATES": {"password_recovery": "100/hour", "login_captcha": "1000/hour"},
}

MEDIA_ROOT = Path(os.environ.get("APP_MEDIA_DIR", BASE_DIR / "media"))
MEDIA_URL = "/media/"


# ثبت خطاها با جزئیات فنی؛ مسیر فایل گزارش با APP_LOG_DIR قابل تنظیم است.
_LOG_DIR = Path(os.environ.get("APP_LOG_DIR", BASE_DIR / "logs"))
_LOG_HANDLERS = {
    "console": {
        "class": "logging.StreamHandler",
        "formatter": "verbose",
    }
}
try:
    _LOG_DIR.mkdir(parents=True, exist_ok=True)
    _LOG_HANDLERS["file"] = {
        "class": "logging.handlers.RotatingFileHandler",
        "filename": str(_LOG_DIR / "application.log"),
        "maxBytes": 5 * 1024 * 1024,
        "backupCount": 5,
        "encoding": "utf-8",
        "formatter": "verbose",
    }
except OSError:
    # اگر مسیر فایل قابل نوشتن نبود، گزارش‌ها همچنان در خروجی کنسول ثبت می‌شوند.
    pass

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {
            "format": "%(asctime)s %(levelname)s %(name)s "
                      "%(pathname)s:%(lineno)d - %(message)s",
        },
    },
    "handlers": _LOG_HANDLERS,
    "root": {
        "handlers": list(_LOG_HANDLERS),
        "level": "INFO",
    },
    "loggers": {
        "django.request": {
            "handlers": list(_LOG_HANDLERS),
            "level": "ERROR",
            "propagate": False,
        },
    },
}
