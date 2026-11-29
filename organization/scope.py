"""محدوده دسترسی: مدیر کل همه‌چیز را می‌بیند؛ مدیر محلی فقط بیمارستان خودش را."""
from .models import Hospital, HospitalRole, OrgUnit, UnitMembership

MAX_LOCAL_MANAGERS_PER_HOSPITAL = 2


def is_general_manager(user):
    return bool(
        user
        and user.is_authenticated
        and (user.is_superuser or getattr(user, "is_general_manager", False))
    )


def managed_hospital_ids(user):
    if not user or not user.is_authenticated:
        return []
    return list(
        HospitalRole.objects.filter(
            user=user, role=HospitalRole.Role.LOCAL_MANAGER, is_active=True
        ).values_list("hospital_id", flat=True)
    )


def can_manage_hospital(user, hospital_id):
    return is_general_manager(user) or hospital_id in managed_hospital_ids(user)


def scoped_hospitals(user):
    qs = Hospital.objects.all()
    if is_general_manager(user):
        return qs
    return qs.filter(id__in=managed_hospital_ids(user))


def scoped_units(user):
    qs = OrgUnit.objects.select_related("hospital", "parent")
    if is_general_manager(user):
        return qs
    return qs.filter(hospital_id__in=managed_hospital_ids(user))


def scoped_memberships(user):
    qs = UnitMembership.objects.select_related("user", "unit", "unit__hospital")
    if is_general_manager(user):
        return qs
    return qs.filter(unit__hospital_id__in=managed_hospital_ids(user))
