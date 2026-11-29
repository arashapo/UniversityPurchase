import re

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


def validate_national_code(value):
    value = str(value or "")
    if not re.fullmatch(r"\d{10}", value):
        raise ValidationError("کد ملی باید ۱۰ رقم باشد.")


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, national_code, password=None, **extra_fields):
        if not national_code:
            raise ValueError("کد ملی الزامی است.")
        validate_national_code(national_code)
        user = self.model(national_code=national_code, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, national_code, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        if extra_fields["is_staff"] is not True:
            raise ValueError("مدیر کل باید is_staff=True داشته باشد.")
        if extra_fields["is_superuser"] is not True:
            raise ValueError("مدیر کل باید is_superuser=True داشته باشد.")
        extra_fields.setdefault("is_general_manager", True)
        if extra_fields["is_general_manager"] is not True:
            raise ValueError("مدیر کل باید is_general_manager=True داشته باشد.")
        extra_fields.setdefault("approval_status", "approved")
        return self.create_user(national_code, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    class RequestedRole(models.TextChoices):
        PURCHASER = "purchaser", "کارپرداز"
        NORMAL_USER = "normal_user", "کاربر عادی"
        MANAGER = "manager", "مدیر"
        WAREHOUSE_KEEPER = "warehouse_keeper", "انباردار"

    class ApprovalStatus(models.TextChoices):
        PENDING = "pending", "در انتظار تأیید"
        APPROVED = "approved", "تأیید شده"
        REJECTED = "rejected", "رد شده"

    national_code = models.CharField(max_length=10, unique=True, validators=[validate_national_code])
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    is_general_manager = models.BooleanField(default=False)
    date_joined = models.DateTimeField(default=timezone.now)

    phone = models.CharField(max_length=20, blank=True, default="")
    position = models.CharField(max_length=100, blank=True, default="")
    hospital = models.ForeignKey(
        "organization.Hospital",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="users",
    )
    requested_role = models.CharField(
        max_length=20, choices=RequestedRole.choices, blank=True, default=""
    )
    approved_role = models.CharField(
        max_length=20, choices=RequestedRole.choices, blank=True, default=""
    )
    approval_status = models.CharField(
        max_length=20, choices=ApprovalStatus.choices, default=ApprovalStatus.PENDING
    )
    reject_reason = models.CharField(max_length=500, blank=True, default="")

    failed_login_count = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    manually_locked = models.BooleanField(default=False)
    must_change_password = models.BooleanField(default=False)
    signature = models.FileField(upload_to="signatures/", blank=True, default="")
    last_seen = models.DateTimeField(null=True, blank=True)

    objects = UserManager()

    USERNAME_FIELD = "national_code"
    REQUIRED_FIELDS = ["first_name", "last_name"]

    class Meta:
        ordering = ["last_name", "first_name"]

    def __str__(self):
        return f"{self.first_name} {self.last_name} ({self.national_code})"

    def is_login_locked(self):
        return bool(self.locked_until and self.locked_until > timezone.now())

    def touch_last_seen(self):
        """برای شمارش کاربران آنلاین؛ برای کم‌کردن نوشتن‌های دیتابیس حداکثر هر ۶۰ ثانیه یک‌بار به‌روزرسانی می‌شود."""
        now = timezone.now()
        if self.last_seen and (now - self.last_seen).total_seconds() < 60:
            return
        type(self).objects.filter(pk=self.pk).update(last_seen=now)
        self.last_seen = now

    def has_valid_signature(self):
        """
        باز성에 صادق است وقتی هم مسیر امضا در دیتابیس پر باشد و هم فایل واقعی روی دیسک وجود داشته باشد.
        صرف ثبت مسیر در دیتابیس به معنای موجود بودن فایل تلقی نمی‌شود.
        """
        if not self.signature:
            return False
        try:
            return self.signature.storage.exists(self.signature.name)
        except (OSError, ValueError):
            return False


class SiteSettings(models.Model):
    """تنظیمات ظاهری کل سامانه (فقط یک ردیف). فقط مدیر کل می‌تواند تغییر دهد."""

    class Theme(models.TextChoices):
        LIGHT = "light", "روشن"
        DARK = "dark", "تیره"
        FANTASY = "fantasy", "فانتزی"
        BLUE = "blue", "آبی"
        RED = "red", "قرمز"

    theme = models.CharField(max_length=20, choices=Theme.choices, default=Theme.LIGHT)
    login_background = models.FileField(upload_to="site/", blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    # قفل خودکار سامانه بر اساس تاریخ (با دستور manage.py set_app_lock تنظیم می‌شود)
    lock_date = models.DateTimeField(null=True, blank=True)
    unlock_code_hash = models.CharField(max_length=255, blank=True, default="")
    unlocked_at = models.DateTimeField(null=True, blank=True)
    unlock_fail_count = models.PositiveIntegerField(default=0)
    unlock_fail_until = models.DateTimeField(null=True, blank=True)

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class AuditLog(models.Model):
    """ثبت فعالیت‌های حساس سامانه؛ فقط برای مشاهده، هیچ‌کس حق ویرایش یا حذف آن را ندارد."""

    user = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="audit_logs"
    )
    action = models.CharField(max_length=40)
    detail = models.CharField(max_length=500, blank=True, default="")
    ip = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
