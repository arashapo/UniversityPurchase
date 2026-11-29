import secrets
import string
from datetime import timedelta
from math import ceil

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from organization.scope import is_general_manager
from notifications.services import notify
from organization.models import HospitalRole
from organization.services import add_membership

from .models import User

MAX_FAILED_LOGINS = 8
LOCK_DURATION = timedelta(minutes=10)
TEMP_PASSWORD_ALPHABET = string.ascii_letters + string.digits


@transaction.atomic
def register_user(*, national_code, first_name, last_name, password, hospital,
                  primary_unit, requested_role, phone="", position=""):
    user = User.objects.create_user(
        national_code=national_code,
        password=password,
        first_name=first_name,
        last_name=last_name,
        hospital=hospital,
        requested_role=requested_role,
        phone=phone,
        position=position,
        approval_status=User.ApprovalStatus.PENDING,
    )
    add_membership(user=user, unit=primary_unit, is_primary=True)
    for role in HospitalRole.objects.filter(hospital=hospital, is_active=True).select_related("user"):
        notify(role.user, f"ثبت‌نام جدید در انتظار تأیید: {first_name} {last_name}", "/ui/admin/users/")
    return user


def _register_failure(user):
    user.failed_login_count += 1
    if user.failed_login_count >= MAX_FAILED_LOGINS:
        user.locked_until = timezone.now() + LOCK_DURATION
        user.failed_login_count = 0
    user.save(update_fields=["failed_login_count", "locked_until"])


@transaction.atomic
def authenticate_for_login(national_code, password):
    """Returns (user, error_message, http_status); lock the account row during failure counting."""
    invalid = "کد ملی یا رمز عبور اشتباه است."
    user = User.objects.select_for_update().filter(national_code=national_code).first()
    if user is None:
        return None, invalid, 400
    if user.manually_locked:
        return None, "حساب شما توسط مدیر قفل شده است.", 423
    if user.is_login_locked():
        minutes = ceil((user.locked_until - timezone.now()).total_seconds() / 60)
        return None, f"حساب شما موقتاً قفل است. {minutes} دقیقهٔ دیگر دوباره تلاش کنید.", 423
    if not user.check_password(password):
        _register_failure(user)
        return None, invalid, 400

    if user.failed_login_count:
        user.failed_login_count = 0
        user.save(update_fields=["failed_login_count"])
    if not user.is_active:
        return None, "حساب شما غیرفعال است.", 403
    if user.approval_status != User.ApprovalStatus.APPROVED and not is_general_manager(user):
        if user.approval_status == User.ApprovalStatus.REJECTED:
            return None, "ثبت‌نام شما تأیید نشد. با مدیر محلی تماس بگیرید.", 403
        return None, "حساب شما هنوز توسط مدیر محلی تأیید نشده است.", 403
    return user, None, 200


@transaction.atomic
def approve_user(user, approved_role):
    if user.approval_status == User.ApprovalStatus.APPROVED:
        raise ValidationError({"detail": "این کاربر قبلاً تأیید شده است."})
    user.approved_role = approved_role
    user.approval_status = User.ApprovalStatus.APPROVED
    user.reject_reason = ""
    user.is_active = True
    user.save()
    notify(user, "حساب شما تأیید شد و اکنون می‌توانید وارد شوید.", "/ui/login/")
    return user


@transaction.atomic
def reject_user(user, reason):
    if user.approval_status == User.ApprovalStatus.APPROVED:
        raise ValidationError({"detail": "کاربر تأییدشده را نمی‌توان رد کرد؛ برای مسدودسازی از غیرفعال‌سازی استفاده کنید."})
    user.approval_status = User.ApprovalStatus.REJECTED
    user.reject_reason = reason
    user.save(update_fields=["approval_status", "reject_reason"])
    notify(user, f"ثبت‌نام شما تأیید نشد: {reason}", "/ui/register/")
    return user


@transaction.atomic
def set_manual_lock(user, locked):
    user.manually_locked = locked
    user.save(update_fields=["manually_locked"])
    return user


@transaction.atomic
def set_active(user, active):
    user.is_active = active
    user.save(update_fields=["is_active"])
    return user


@transaction.atomic
def reset_password(user):
    temp = "".join(secrets.choice(TEMP_PASSWORD_ALPHABET) for _ in range(12))
    user.set_password(temp)
    user.must_change_password = True
    user.failed_login_count = 0
    user.locked_until = None
    user.save(update_fields=["password", "must_change_password", "failed_login_count", "locked_until"])
    return temp
