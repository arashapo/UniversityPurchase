"""Process-local maintenance gate for the single-process Waitress deployment.

The restore endpoint is exempt so it can drain active requests and perform the
restore while every other incoming request receives HTTP 503.
"""
import threading
import time

from django.http import JsonResponse

RESTORE_PATH = "/api/accounts/backups/restore/"
_condition = threading.Condition()
_maintenance = False
_active_requests = 0


def begin_maintenance(timeout=120):
    """Block new requests and wait for in-flight requests to finish."""
    global _maintenance
    deadline = time.monotonic() + timeout
    with _condition:
        if _maintenance:
            raise RuntimeError("عملیات نگهداری دیگری در حال اجراست.")
        _maintenance = True
        while _active_requests:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                _maintenance = False
                _condition.notify_all()
                raise TimeoutError("درخواست‌های فعال در زمان مجاز پایان نیافتند؛ بازیابی شروع نشد.")
            _condition.wait(min(remaining, 0.5))


def end_maintenance():
    global _maintenance
    with _condition:
        _maintenance = False
        _condition.notify_all()


class MaintenanceMiddleware:
    """Reject new requests during restore; intended for one Waitress process."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        global _active_requests
        if request.path == RESTORE_PATH and request.method == "POST":
            return self.get_response(request)

        with _condition:
            if _maintenance:
                return JsonResponse(
                    {"detail": "سامانه در حال بازیابی اطلاعات است؛ چند دقیقه دیگر دوباره تلاش کنید."},
                    status=503,
                )
            _active_requests += 1

        try:
            return self.get_response(request)
        finally:
            with _condition:
                _active_requests -= 1
                _condition.notify_all()
