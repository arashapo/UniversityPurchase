from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from organization.models import Hospital, OrgUnit

from .models import User, validate_national_code


class RegisterSerializer(serializers.Serializer):
    national_code = serializers.CharField(max_length=10, validators=[validate_national_code])
    first_name = serializers.CharField(max_length=100)
    last_name = serializers.CharField(max_length=100)
    password = serializers.CharField(write_only=True)
    hospital = serializers.PrimaryKeyRelatedField(queryset=Hospital.objects.filter(is_active=True))
    primary_unit = serializers.PrimaryKeyRelatedField(queryset=OrgUnit.objects.filter(is_active=True))
    requested_role = serializers.ChoiceField(choices=User.RequestedRole.choices)
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True, default="")
    position = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")

    def validate(self, attrs):
        if User.objects.filter(national_code=attrs["national_code"]).exists():
            raise serializers.ValidationError("ثبت‌نام انجام نشد. کد ملی را بررسی کنید.")
        if attrs["primary_unit"].hospital_id != attrs["hospital"].pk:
            raise serializers.ValidationError({"primary_unit": "واحد اصلی باید در همان بیمارستان باشد."})
        try:
            validate_password(attrs["password"])
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": list(exc.messages)})
        return attrs


class LoginSerializer(serializers.Serializer):
    national_code = serializers.CharField()
    password = serializers.CharField(write_only=True)
    captcha_answer = serializers.CharField(write_only=True, max_length=2)


class ChangePasswordSerializer(serializers.Serializer):
    old_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(write_only=True)

    def validate(self, attrs):
        user = self.context["request"].user
        if not user.check_password(attrs["old_password"]):
            raise serializers.ValidationError({"old_password": "رمز فعلی اشتباه است."})
        try:
            validate_password(attrs["new_password"], user=user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"new_password": list(exc.messages)})
        return attrs


class ApproveSerializer(serializers.Serializer):
    approved_role = serializers.ChoiceField(choices=User.RequestedRole.choices)


class RejectSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500)


class UserSerializer(serializers.ModelSerializer):
    hospital_name = serializers.SerializerMethodField()

    def get_hospital_name(self, obj):
        return obj.hospital.name if obj.hospital_id else ""

    class Meta:
        model = User
        fields = [
            "id", "national_code", "first_name", "last_name", "phone", "position", "hospital",
            "hospital_name", "requested_role", "approved_role", "approval_status", "reject_reason",
            "is_active", "manually_locked", "locked_until", "must_change_password",
        ]
        read_only_fields = fields
