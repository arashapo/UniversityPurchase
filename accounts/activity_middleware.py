"""ثبت آخرین زمان فعالیت هر کاربر، برای شمارش کاربران آنلاین (فقط برای مدیر کل قابل مشاهده)."""

import logging

logger = logging.getLogger(__name__)


class TrackLastSeenMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        user = getattr(request, "user", None)
        if user is not None and getattr(user, "is_authenticated", False):
            try:
                user.touch_last_seen()
            except Exception:
                logger.exception("Failed to update last_seen for authenticated user_id=%s", user.pk)
        return response
