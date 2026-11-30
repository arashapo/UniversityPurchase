from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from accounts.permissions import IsApprovedActiveUser
from rest_framework.response import Response

from .models import Hospital, HospitalRole
from accounts.models import User
from .permissions import IsGeneralManager
from .scope import can_manage_hospital, scoped_hospitals, scoped_memberships, scoped_units
from .serializers import (
    HospitalRoleSerializer,
    HospitalSerializer,
    OrgUnitSerializer,
    UnitMembershipSerializer,
)
from .services import (
    add_membership,
    assign_local_manager,
    deactivate_membership,
    revoke_local_manager,
    set_primary_membership,
)


def _int_param(request, name):
    value = request.query_params.get(name)
    if value in (None, ""):
        return None
    if not value.isdigit():
        raise ValidationError({name: "مقدار نامعتبر است."})
    return int(value)


class HospitalViewSet(viewsets.ModelViewSet):
    serializer_class = HospitalSerializer

    def get_queryset(self):
        return scoped_hospitals(self.request.user).order_by("name")

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [IsApprovedActiveUser()]
        return [IsApprovedActiveUser(), IsGeneralManager()]

    def perform_destroy(self, instance):
        instance.is_active = False
        instance.save(update_fields=["is_active", "updated_at"])


class OrgUnitViewSet(viewsets.ModelViewSet):
    serializer_class = OrgUnitSerializer

    def get_queryset(self):
        qs = scoped_units(self.request.user)
        hospital_id = _int_param(self.request, "hospital")
        parent_id = _int_param(self.request, "parent")
        if hospital_id:
            qs = qs.filter(hospital_id=hospital_id)
        if parent_id:
            qs = qs.filter(parent_id=parent_id)
        return qs.order_by("name")

    def perform_create(self, serializer):
        hospital = serializer.validated_data["hospital"]
        if not can_manage_hospital(self.request.user, hospital.pk):
            raise PermissionDenied("این بیمارستان در محدوده دسترسی شما نیست.")
        serializer.save()

    def perform_update(self, serializer):
        if not can_manage_hospital(self.request.user, serializer.instance.hospital_id):
            raise PermissionDenied("این واحد در محدوده دسترسی شما نیست.")
        serializer.save()

    def perform_destroy(self, instance):
        instance.is_active = False
        instance.save(update_fields=["is_active", "updated_at"])


class UnitMembershipViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = UnitMembershipSerializer

    def get_queryset(self):
        qs = scoped_memberships(self.request.user)
        user_id = _int_param(self.request, "user")
        unit_id = _int_param(self.request, "unit")
        if user_id:
            qs = qs.filter(user_id=user_id)
        if unit_id:
            qs = qs.filter(unit_id=unit_id)
        return qs

    def perform_create(self, serializer):
        unit = serializer.validated_data["unit"]
        if not can_manage_hospital(self.request.user, unit.hospital_id):
            raise PermissionDenied("این واحد در محدوده دسترسی شما نیست.")
        if not unit.is_active:
            raise ValidationError({"unit": "واحد غیرفعال است."})
        serializer.instance = add_membership(
            user=serializer.validated_data["user"],
            unit=unit,
            is_primary=serializer.validated_data.get("is_primary", False),
        )

    def perform_destroy(self, instance):
        deactivate_membership(instance)

    @action(detail=True, methods=["post"], url_path="set-primary")
    def set_primary(self, request, pk=None):
        membership = set_primary_membership(self.get_object())
        return Response(self.get_serializer(membership).data)


class HospitalRoleViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet,
):
    """مدیران محلی؛ فقط مدیر کل تعریف و لغو می‌کند."""

    serializer_class = HospitalRoleSerializer
    permission_classes = [IsApprovedActiveUser, IsGeneralManager]

    def get_queryset(self):
        qs = HospitalRole.objects.select_related("user", "hospital").filter(
            role=HospitalRole.Role.LOCAL_MANAGER, is_active=True
        )
        hospital_id = _int_param(self.request, "hospital")
        if hospital_id:
            qs = qs.filter(hospital_id=hospital_id)
        return qs.order_by("id")

    def perform_create(self, serializer):
        serializer.instance = assign_local_manager(
            user=serializer.validated_data["user"],
            hospital=serializer.validated_data["hospital"],
        )

    @action(detail=True, methods=["post"])
    def revoke(self, request, pk=None):
        role = self.get_object()
        if role.role != HospitalRole.Role.LOCAL_MANAGER:
            raise ValidationError({"detail": "این نقش، مدیر محلی نیست."})
        revoke_local_manager(role)
        return Response(status=204)


class HospitalPurchaserViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = HospitalRoleSerializer
    permission_classes = [IsApprovedActiveUser]

    def get_queryset(self):
        qs = HospitalRole.objects.select_related("user", "hospital").filter(
            role=HospitalRole.Role.PROCUREMENT_AGENT,
            is_active=True,
        )
        hospital_id = _int_param(self.request, "hospital")
        if not hospital_id:
            return qs if self.action == "revoke" else qs.none()
        if not can_manage_hospital(self.request.user, hospital_id):
            raise PermissionDenied("این بیمارستان در محدوده دسترسی شما نیست.")
        return qs.filter(hospital_id=hospital_id).order_by("user__last_name", "user__first_name")

    def create(self, request, *args, **kwargs):
        hospital_id = request.data.get("hospital")
        user_id = request.data.get("user")
        if not str(hospital_id or "").isdigit() or not str(user_id or "").isdigit():
            raise ValidationError({"detail": "بیمارستان و کاربر باید مشخص شوند."})
        hospital = Hospital.objects.filter(pk=int(hospital_id), is_active=True).first()
        user = User.objects.filter(pk=int(user_id)).first()
        if not hospital or not user:
            raise ValidationError({"detail": "بیمارستان یا کاربر پیدا نشد."})
        if not can_manage_hospital(request.user, hospital.pk):
            raise PermissionDenied("این بیمارستان در محدوده دسترسی شما نیست.")
        if user.hospital_id != hospital.pk:
            raise ValidationError({"user": "کاربر باید متعلق به همین بیمارستان باشد."})
        if not user.is_active or user.approval_status != User.ApprovalStatus.APPROVED:
            raise ValidationError({"user": "فقط کاربر فعال و تأییدشده را می‌توان کارپرداز کرد."})
        role = HospitalRole.objects.filter(
            user=user, hospital=hospital, role=HospitalRole.Role.PROCUREMENT_AGENT
        ).first()
        if role and role.is_active:
            return Response(self.get_serializer(role).data, status=200)
        if role:
            role.is_active = True
            role.save(update_fields=["is_active", "updated_at"])
        else:
            role = HospitalRole.objects.create(
                user=user, hospital=hospital, role=HospitalRole.Role.PROCUREMENT_AGENT
            )
        return Response(self.get_serializer(role).data, status=201)

    @action(detail=True, methods=["post"])
    def revoke(self, request, pk=None):
        role = self.get_object()
        if role.role != HospitalRole.Role.PROCUREMENT_AGENT:
            raise ValidationError({"detail": "این نقش کارپردازی نیست."})
        if not can_manage_hospital(request.user, role.hospital_id):
            raise PermissionDenied("این بیمارستان در محدوده دسترسی شما نیست.")
        role.is_active = False
        role.save(update_fields=["is_active", "updated_at"])
        return Response(status=204)
