from django.conf import settings
from django.db import models
from django.db.models import Q


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Hospital(TimeStampedModel):
    name = models.CharField(max_length=200)
    code = models.CharField(max_length=20, unique=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class OrgUnit(TimeStampedModel):
    """واحد سازمانی؛ درخت با عمق نامحدود. هر واحد در یک بیمارستان است."""

    hospital = models.ForeignKey(Hospital, on_delete=models.PROTECT, related_name="units")
    parent = models.ForeignKey(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="children"
    )
    name = models.CharField(max_length=200)
    code = models.CharField(max_length=30)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["hospital", "code"], name="unique_unit_code_per_hospital"),
        ]

    def __str__(self):
        return self.name


class UnitMembership(TimeStampedModel):
    """عضویت کاربر در واحد. هر کاربر چند عضویت دارد ولی فقط یک واحد اصلی فعال."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="memberships"
    )
    unit = models.ForeignKey(OrgUnit, on_delete=models.PROTECT, related_name="memberships")
    is_primary = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=["user", "unit"], name="unique_user_unit_membership"),
            models.UniqueConstraint(
                fields=["user"],
                condition=Q(is_primary=True, is_active=True),
                name="one_active_primary_per_user",
            ),
        ]


class HospitalRole(TimeStampedModel):
    class Role(models.TextChoices):
        LOCAL_MANAGER = "local_manager", "مدیر محلی"
        PROCUREMENT_AGENT = "procurement_agent", "کارپرداز"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="hospital_roles"
    )
    hospital = models.ForeignKey(Hospital, on_delete=models.PROTECT, related_name="roles")
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.LOCAL_MANAGER)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "hospital", "role"],
                condition=Q(is_active=True),
                name="unique_active_role_per_hospital",
            ),
        ]
