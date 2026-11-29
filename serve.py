"""اجرای عملیاتی با Waitress (روی ویندوز هم پایدار است). دیگر به runserver نیاز نیست."""
import os

from waitress import serve

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "procurement.settings")

from django.core.wsgi import get_wsgi_application  # noqa: E402

application = get_wsgi_application()

if __name__ == "__main__":
    host = os.environ.get("APP_HOST", "0.0.0.0")
    port = int(os.environ.get("APP_PORT", "8000"))
    print(f"سامانه روی http://{host}:{port} در حال اجراست")
    threads = int(os.environ.get("APP_THREADS", "16"))
    if threads < 1:
        raise ValueError("APP_THREADS باید عددی بزرگ‌تر از صفر باشد.")
    serve(application, host=host, port=port, threads=threads)
