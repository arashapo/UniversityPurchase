"""اجرای عملیاتی با Waitress (روی ویندوز هم پایدار است)."""
import base64
import os
import secrets
from pathlib import Path

CONFIG_FILE = Path(
    os.environ.get(
        "APP_CONFIG_FILE",
        r"C:\ProgramData\Procurement\config.env",
    )
)


def _load_config_file():
    """Load KEY=VALUE settings without overriding the process environment."""
    if not CONFIG_FILE.is_file():
        return

    lines = CONFIG_FILE.read_text(encoding="utf-8-sig").splitlines()
    parsed = {}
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
            parsed[name] = value
            os.environ.setdefault(name, value)

    # A fresh installation needs one persistent AES-256 key before its first backup.
    if not os.environ.get("BACKUP_ENCRYPTION_KEY"):
        existing_lines = CONFIG_FILE.read_text(encoding="utf-8-sig").splitlines()
        key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii").rstrip("=")
        replacement = f"BACKUP_ENCRYPTION_KEY={key}"
        found = False
        for index, raw_line in enumerate(existing_lines):
            if raw_line.strip().startswith("BACKUP_ENCRYPTION_KEY="):
                existing_lines[index] = replacement
                found = True
                break
        if not found:
            existing_lines.append(replacement)
        CONFIG_FILE.write_text(
            "\n".join(existing_lines) + "\n",
            encoding="utf-8",
        )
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
