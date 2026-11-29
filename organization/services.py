from django.db import transaction
from rest_framework.exceptions import ValidationError

from .models import Hospital, HospitalRole, UnitMembership
from .scope import MAX_LOCAL_MANAGERS_PER_HOSPITAL


@transaction.atomic
def add_membership(*, user, unit, is_primary=False):
    # عملیات عضویت‌های یک کاربر را سریالی می‌کند تا دو واحد اصلی همزمان ساخته نشود.
    user = type(user).objects.select_for_update().get(pk=user.pk)
    existing = UnitMembership.objects.filter(user=user, unit=unit).first()
    if existing and existing.is_active:
        raise ValidationError({"unit": "این کاربر قبلاً عضو این واحد است."})

    has_primary = UnitMembership.objects.filter(user=user, is_primary=True, is_active=True).exists()
    make_primary = is_primary or not has_primary
    if make_primary:
        UnitMembership.objects.filter(user=user, is_primary=True, is_active=True).update(is_primary=False)

    membership = existing or UnitMembership(user=user, unit=unit)
    membership.is_active = True
    membership.is_primary = make_primary
    membership.save()
    return membership


@transaction.atomic
def set_primary_membership(membership):
    type(membership.user).objects.select_for_update().get(pk=membership.user_id)
    membership = UnitMembership.objects.select_for_update().get(pk=membership.pk)
    if not membership.is_active:
        raise ValidationError({"detail": "عضویت غیرفعال را نمی‌توان اصلی کرد."})
    UnitMembership.objects.filter(
        user_id=membership.user_id, is_primary=True, is_active=True
    ).exclude(pk=membership.pk).update(is_primary=False)
    membership.is_primary = True
    membership.save(update_fields=["is_primary", "updated_at"])
    return membership


@transaction.atomic
def deactivate_membership(membership):
    type(membership.user).objects.select_for_update().get(pk=membership.user_id)
    membership = UnitMembership.objects.select_for_update().get(pk=membership.pk)
    if membership.is_primary and membership.is_active:
        raise ValidationError(
            {"detail": "این واحد اصلی کاربر است. ابتدا واحد اصلی دیگری تعیین کنید."}
        )
    membership.is_active = False
    membership.save(update_fields=["is_active", "updated_at"])
    return membership


@transaction.atomic
def assign_local_manager(*, user, hospital):
    if not user.is_active or user.approval_status != "approved":
        raise ValidationError({"user": "مدیر محلی باید کاربر فعال و تأییدشده باشد."})
    # قفل روی ردیف بیمارستان تا دو درخواست همزمان از سقف ۲ عبور نکنند
    Hospital.objects.select_for_update().get(pk=hospital.pk)
    role = HospitalRole.Role.LOCAL_MANAGER
    active = HospitalRole.objects.filter(hospital=hospital, role=role, is_active=True)
    if active.filter(user=user).exists():
        raise ValidationError({"user": "این کاربر قبلاً مدیر محلی این بیمارستان است."})
    if active.count() >= MAX_LOCAL_MANAGERS_PER_HOSPITAL:
        raise ValidationError(
            {"hospital": f"حداکثر {MAX_LOCAL_MANAGERS_PER_HOSPITAL} مدیر محلی برای هر بیمارستان مجاز است."}
        )
    return HospitalRole.objects.create(user=user, hospital=hospital, role=role)


@transaction.atomic
def revoke_local_manager(role):
    role.is_active = False
    role.save(update_fields=["is_active", "updated_at"])
    return role
