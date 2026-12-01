"""اجرای عملیاتی با Waitress؛ پشتیبانی از نصب معمولی و بسته Portable ویندوز."""
import base64
import os
import secrets
import sys
from pathlib import Path

IS_PORTABLE = bool(getattr(sys, "frozen", False) or os.environ.get("APP_PORTABLE") == "1")
APP_ROOT = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent

if IS_PORTABLE:
    # همه داده‌های قابل‌تغییر کنار پوشه Portable نگهداری می‌شوند.
    DATA_ROOT = Path(os.environ.setdefault("APP_DATA_DIR", str(APP_ROOT / "data"))).resolve()
    os.environ.setdefault("APP_MEDIA_DIR", str(DATA_ROOT / "media"))
    os.environ.setdefault("APP_STATIC_ROOT", str(DATA_ROOT / "staticfiles"))
    os.environ.setdefault("BACKUP_DIR", str(DATA_ROOT / "backups"))
    os.environ.setdefault("APP_LOG_DIR", str(DATA_ROOT / "logs"))
    default_config = APP_ROOT / "config" / "config.env"
else:
    default_config = Path(r"C:\ProgramData\Procurement\config.env")

CONFIG_FILE = Path(os.environ.get("APP_CONFIG_FILE", str(default_config)))


def _write_initial_portable_config():
    """Create first-run secrets and a safe editable PostgreSQL configuration."""
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    data_root = Path(os.environ["APP_DATA_DIR"])
    for folder in (
        data_root,
        Path(os.environ["APP_MEDIA_DIR"]),
        Path(os.environ["APP_STATIC_ROOT"]),
        Path(os.environ["BACKUP_DIR"]),
        Path(os.environ["APP_LOG_DIR"]),
    ):
        folder.mkdir(parents=True, exist_ok=True)

    django_key = secrets.token_urlsafe(64)
    backup_key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii").rstrip("=")
    initial = [
        "# تنظیمات خصوصی نسخه Portable؛ این فایل را منتشر یا در Git ثبت نکنید.",
        f"DJANGO_SECRET_KEY={django_key}",
        f"BACKUP_ENCRYPTION_KEY={backup_key}",
        "DJANGO_DEBUG=0",
        "DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1",
        "DJANGO_CSRF_ORIGINS=http://localhost:8000,http://127.0.0.1:8000",
        "DB_NAME=procurement",
        "DB_USER=postgres",
        "DB_PASSWORD=",
        "DB_HOST=127.0.0.1",
        "DB_PORT=5432",
        "APP_HOST=0.0.0.0",
        "APP_PORT=8000",
        "APP_THREADS=16",
    ]
    CONFIG_FILE.write_text("\n".join(initial) + "\n", encoding="utf-8")


def _load_config_file():
    """Load KEY=VALUE settings without overriding the process environment."""
    if IS_PORTABLE and not CONFIG_FILE.is_file():
        _write_initial_portable_config()

    if not CONFIG_FILE.is_file():
        return

    lines = CONFIG_FILE.read_text(encoding="utf-8-sig").splitlines()
    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.strip()
        value = value.strip()
        if value[:1] in ("'", '"') and value[-1:] == value[:1]:
            value = value[1:-1]
        if name:
            os.environ.setdefault(name, value)

    # A missing backup key is generated once and persisted in the private config.
    if not os.environ.get("BACKUP_ENCRYPTION_KEY"):
        key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii").rstrip("=")
        updated = list(lines)
        updated.append(f"BACKUP_ENCRYPTION_KEY={key}")
        CONFIG_FILE.write_text("\n".join(updated) + "\n", encoding="utf-8")
        os.environ["BACKUP_ENCRYPTION_KEY"] = key


_load_config_file()

from waitress import serve

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "procurement.settings")

from django.core.wsgi import get_wsgi_application  # noqa: E402
from django.core.management import call_command  # noqa: E402
from django.conf import settings  # noqa: E402

application = get_wsgi_application()


def _prepare_static_files():
    """Collect bundled web assets on first launch so Waitress can serve them."""
    font_file = settings.STATIC_ROOT / "web" / "fonts" / "Vazirmatn-Variable.woff2"
    if not font_file.is_file():
        print("در حال آماده‌سازی فایل‌های ظاهری سامانه...")
        call_command("collectstatic", interactive=False, verbosity=0)
    if not font_file.is_file():
        raise RuntimeError(
            "فونت Vazirmatn در فایل‌های static پیدا نشد؛ بسته برنامه را بررسی کنید."
        )


if __name__ == "__main__":
    _prepare_static_files()
    host = os.environ.get("APP_HOST", "0.0.0.0")
    port = int(os.environ.get("APP_PORT", "8000"))
    print(f"سامانه روی http://{host}:{port} در حال اجراست")
    threads = int(os.environ.get("APP_THREADS", "16"))
    if threads < 1:
        raise ValueError("APP_THREADS باید عددی بزرگ‌تر از صفر باشد.")
    serve(application, host=host, port=port, threads=threads)
