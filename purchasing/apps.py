from django.apps import AppConfig


class PurchasingConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "purchasing"
    verbose_name = "درخواست خرید"

    def ready(self):
        from . import signals  # noqa: F401
