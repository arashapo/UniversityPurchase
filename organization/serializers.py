from rest_framework import serializers

from accounts.models import User

from .models import Hospital, HospitalRole, OrgUnit, UnitMembership


class HospitalSerializer(serializers.ModelSerializer):
    class Meta:
        model = Hospital
        fields = ["id", "name", "code", "is_active", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]


class OrgUnitSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrgUnit
        fields = [
            "id", "hospital", "parent", "name", "code", "is_active", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate(self, attrs):
        instance = self.instance
        if instance and "hospital" in attrs and attrs["hospital"] != instance.hospital:
            raise serializers.ValidationError(
                {"hospital": "بیمارستان واحد پس از ایجاد قابل تغییر نیست."}
            )
        hospital = attrs.get("hospital") or (instance.hospital if instance else None)
        parent = attrs["parent"] if "parent" in attrs else (instance.parent if instance else None)
        if parent is not None:
            if hospital is None or parent.hospital_id != hospital.pk:
                raise serializers.ValidationError(
                    {"parent": "واحد والد باید در همان بیمارستان باشد."}
                )
            node = parent
            while node is not None:
                if instance and node.pk == instance.pk:
                    raise serializers.ValidationError(
                        {"parent": "این ساختار حلقه ایجاد می‌کند."}
                    )
                node = node.parent
        return attrs


class UnitMembershipSerializer(serializers.ModelSerializer):
    user = serializers.PrimaryKeyRelatedField(queryset=User.objects.all())
    unit = serializers.PrimaryKeyRelatedField(queryset=OrgUnit.objects.select_related("hospital"))

    class Meta:
        model = UnitMembership
        fields = ["id", "user", "unit", "is_primary", "is_active", "created_at", "updated_at"]
        read_only_fields = ["id", "is_active", "created_at", "updated_at"]

    def get_validators(self):
        # اعتبارسنجی یکتایی در سرویس انجام می‌شود تا عضویت غیرفعال قابل فعال‌سازی باشد
        return []


class HospitalRoleSerializer(serializers.ModelSerializer):
    user = serializers.PrimaryKeyRelatedField(queryset=User.objects.all())
    hospital = serializers.PrimaryKeyRelatedField(queryset=Hospital.objects.all())

    class Meta:
        model = HospitalRole
        fields = ["id", "user", "hospital", "role", "is_active", "created_at"]
        read_only_fields = ["id", "role", "is_active", "created_at"]

    def get_validators(self):
        return []
