import secrets
import time

from django.contrib.auth import login as auth_login
from django.contrib.auth import logout as auth_logout
from django.contrib.auth import update_session_auth_hash
from django.http import FileResponse, Http404
from django.db import transaction
from django.db.models import ProtectedError, RestrictedError
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from notifications.services import notify
from organization.models import HospitalRole, UnitMembership
from datetime import timedelta

from django.utils import timezone as dj_timezone
from organization.permissions import IsGeneralManager
from organization.scope import is_general_manager, managed_hospital_ids

from . import services
from .audit import log_action
from .models import AuditLog, SiteSettings, User
from .permissions import IsApprovedActiveUser, IsLocalManagerOrGeneralManager
from .serializers import (
    ApproveSerializer,
    ChangePasswordSerializer,
    LoginSerializer,
    RegisterSerializer,
    RejectSerializer,
    UserSerializer,
)


class RegisterView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        ser = RegisterSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        services.register_user(**ser.validated_data)
        return Response(
            {"detail": "ثبت‌نام شما ثبت شد و پس از تأیید مدیر محلی فعال می‌شود."},
            status=201,
        )


class CaptchaView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login_captcha"

    def get(self, request):
        left = secrets.randbelow(9) + 1
        right = secrets.randbelow(9) + 1
        request.session["login_captcha_answer"] = str(left + right)
        request.session["login_captcha_expires"] = int(time.time()) + 300
        request.session.modified = True
        return Response({"question": f"{left} + {right} = ؟"})


class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        expected = request.session.pop("login_captcha_answer", None)
        expires = request.session.pop("login_captcha_expires", 0)
        request.session.modified = True
        ser = LoginSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        supplied = ser.validated_data["captcha_answer"].strip()
        if not expected or int(time.time()) > int(expires) or not secrets.compare_digest(supplied, expected):
            return Response({"captcha_answer": ["کد امنیتی اشتباه است یا منقضی شده؛ دوباره تلاش کنید."]}, status=400)
        user, error, status_code = services.authenticate_for_login(
            ser.validated_data["national_code"], ser.validated_data["password"]
        )
        if error:
            log_action(None, "login_failed", "تلاش برای ورود ناموفق", request)
            return Response({"detail": error}, status=status_code)
        auth_login(request, user)
        log_action(user, "login_success", "", request)
        return Response(UserSerializer(user).data)


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        log_action(request.user, "logout", "", request)
        auth_logout(request)
        return Response(status=204)


class MeView(APIView):
    permission_classes = [IsAuthenticated]
    allow_during_password_change = True

    def get(self, request):
        data = UserSerializer(request.user).data
        data["is_superuser"] = bool(request.user.is_superuser)
        data["is_general_manager"] = is_general_manager(request.user)
        data["is_manager"] = data["is_general_manager"] or bool(managed_hospital_ids(request.user))
        data["is_purchaser"] = HospitalRole.objects.filter(
            user=request.user,
            hospital_id=request.user.hospital_id,
            role=HospitalRole.Role.PROCUREMENT_AGENT,
            is_active=True,
        ).exists()
        data["has_signature"] = request.user.has_valid_signature()
        data["signature_missing"] = bool(request.user.signature) and not request.user.has_valid_signature()
        return Response(data)


class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]
    allow_during_password_change = True

    def post(self, request):
        ser = ChangePasswordSerializer(data=request.data, context={"request": request})
        ser.is_valid(raise_exception=True)
        user = request.user
        user.set_password(ser.validated_data["new_password"])
        user.must_change_password = False
        user.save(update_fields=["password", "must_change_password"])
        update_session_auth_hash(request, user)
        log_action(user, "password_change", "", request)
        return Response({"detail": "رمز عبور با موفقیت تغییر کرد."})


class UserManagementViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet
):
    serializer_class = UserSerializer
    permission_classes = [IsApprovedActiveUser, IsLocalManagerOrGeneralManager]

    def get_queryset(self):
        qs = User.objects.select_related("hospital")
        user = self.request.user
        if not is_general_manager(user):
            qs = qs.filter(hospital_id__in=managed_hospital_ids(user))
        status = self.request.query_params.get("status")
        if status in dict(User.ApprovalStatus.choices):
            qs = qs.filter(approval_status=status)
        return qs.order_by("-date_joined")

    def destroy(self, request, *args, **kwargs):
        target = self.get_object()
        if target.pk == request.user.pk:
            return Response({"detail": "حذف حساب خودتان امکان‌پذیر نیست."}, status=400)
        if is_general_manager(target):
            return Response({"detail": "حساب مدیر کل قابل حذف نیست."}, status=400)
        is_local_manager = HospitalRole.objects.filter(user=target, is_active=True).exists()
        if is_local_manager and not is_general_manager(request.user):
            return Response({"detail": "فقط مدیر کل می‌تواند مدیر محلی را حذف کند."}, status=403)
        try:
            with transaction.atomic():
                UnitMembership.objects.filter(user=target).delete()
                HospitalRole.objects.filter(user=target).delete()
                target.delete()
        except (ProtectedError, RestrictedError):
            return Response({
                "detail": "این کاربر در درخواست‌ها، گردش تأیید یا کارپردازی سابقه دارد و حذف نمی‌شود. "
                          "به‌جای حذف، کاربر را غیرفعال کنید.",
            }, status=409)
        log_action(request.user, "user_delete", f"{target.first_name} {target.last_name} ({target.national_code})", request)
        return Response(status=204)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        target = self.get_object()
        ser = ApproveSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        services.approve_user(target, ser.validated_data["approved_role"])
        log_action(request.user, "user_approve", f"{target.first_name} {target.last_name} ({target.national_code})", request)
        return Response(UserSerializer(target).data)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        target = self.get_object()
        ser = RejectSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        services.reject_user(target, ser.validated_data["reason"])
        log_action(request.user, "user_reject", f"{target.first_name} {target.last_name} ({target.national_code})", request)
        return Response(UserSerializer(target).data)

    @action(detail=True, methods=["post"])
    def lock(self, request, pk=None):
        target = services.set_manual_lock(self.get_object(), True)
        log_action(request.user, "user_lock", f"{target.first_name} {target.last_name} ({target.national_code})", request)
        return Response(UserSerializer(target).data)

    @action(detail=True, methods=["post"])
    def unlock(self, request, pk=None):
        target = services.set_manual_lock(self.get_object(), False)
        log_action(request.user, "user_unlock", f"{target.first_name} {target.last_name} ({target.national_code})", request)
        return Response(UserSerializer(target).data)

    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        target = services.set_active(self.get_object(), False)
        log_action(request.user, "user_deactivate", f"{target.first_name} {target.last_name} ({target.national_code})", request)
        return Response(UserSerializer(target).data)

    @action(detail=True, methods=["post"])
    def reactivate(self, request, pk=None):
        target = services.set_active(self.get_object(), True)
        log_action(request.user, "user_reactivate", f"{target.first_name} {target.last_name} ({target.national_code})", request)
        return Response(UserSerializer(target).data)

    @action(detail=True, methods=["post"], url_path="reset-password")
    def reset_password(self, request, pk=None):
        target = self.get_object()
        temp = services.reset_password(target)
        log_action(
            request.user, "password_reset",
            f"بازنشانی رمز کاربر با شناسه {target.pk}", request,
        )
        return Response({
            "detail": "رمز موقت ساخته شد. کاربر باید در اولین ورود آن را تغییر دهد.",
            "temporary_password": temp,
        })


# ---------- امضای کاربر (فقط فایل PNG یا JPG، تا ۳۰۰ کیلوبایت) ----------
from django.core.files.base import ContentFile  # noqa: E402
from django.utils import timezone as _tz  # noqa: E402
from rest_framework.parsers import MultiPartParser  # noqa: E402

_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_JPEG_MAGIC = b"\xff\xd8\xff"
_MAX_SIGNATURE_BYTES = 300 * 1024


class SignatureView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser]
    allow_during_password_change = True

    def get(self, request):
        sig = request.user.signature
        if not sig or not request.user.has_valid_signature():
            raise Http404
        ctype = "image/jpeg" if sig.name.lower().endswith((".jpg", ".jpeg")) else "image/png"
        try:
            resp = FileResponse(sig.open("rb"), content_type=ctype)
        except OSError:
            # مسیر در دیتابیس ثبت شده ولی فایل روی دیسک نیست؛ ۵۰۰ ایجاد نمی‌شود.
            raise Http404
        resp["Cache-Control"] = "no-store"
        resp["X-Content-Type-Options"] = "nosniff"
        return resp

    def post(self, request):
        f = request.FILES.get("signature")
        if f is None:
            return Response({"detail": "فایل امضا را انتخاب کنید."}, status=400)
        if f.size > _MAX_SIGNATURE_BYTES:
            return Response({"detail": "حجم امضا نباید بیشتر از ۳۰۰ کیلوبایت باشد."}, status=400)
        data = f.read()
        if data.startswith(_PNG_MAGIC):
            ext = ".png"
        elif data.startswith(_JPEG_MAGIC):
            ext = ".jpg"
        else:
            return Response({"detail": "فقط فایل PNG یا JPG مجاز است."}, status=400)
        user = request.user
        old_signature_name = user.signature.name
        signature_storage = user.signature.storage
        stamp = _tz.now().strftime("%Y%m%d%H%M%S")
        try:
            user.signature.save(f"{user.pk}-{stamp}{ext}", ContentFile(data), save=True)
        except (OSError, ValueError) as exc:
            return Response({"detail": "ذخیره‌سازی امضا با مشکل مواجه شد. لطفاً دوباره تلاش کنید."}, status=400)
        # قبل از تأیید موفقیت، وجود واقعی فایل بررسی شود.
        if not user.has_valid_signature():
            return Response({"detail": "ذخیره‌سازی امضا با مشکل مواجه شد. لطفاً دوباره تلاش کنید."}, status=400)
        if old_signature_name and old_signature_name != user.signature.name:
            _safe_storage_delete(signature_storage, old_signature_name)
        return Response({"detail": "امضای شما ثبت شد.", "has_signature": True})



class PublicOrgView(APIView):
    """فهرست عمومی بیمارستان‌ها و واحدها فقط برای فرم ثبت‌نام (بدون اطلاعات حساس)."""

    permission_classes = [AllowAny]

    def get(self, request):
        from organization.models import Hospital, OrgUnit

        hospitals = list(Hospital.objects.filter(is_active=True).values("id", "name"))
        units = list(OrgUnit.objects.filter(is_active=True).values("id", "name", "hospital_id"))
        return Response({"hospitals": hospitals, "units": units})



class ForgotPasswordView(APIView):
    """کاربر درخواست رمز موقت می‌دهد؛ مدیران محلی بیمارستانش مطلع می‌شوند. پاسخ همیشه یکسان است."""

    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "password_recovery"

    def post(self, request):
        nc = str(request.data.get("national_code", "")).strip()
        user = User.objects.filter(national_code=nc).first()
        if user and user.hospital_id:
            for role in HospitalRole.objects.filter(hospital_id=user.hospital_id, is_active=True).select_related("user"):
                notify(role.user, f"{user.first_name} {user.last_name} درخواست رمز موقت داده است.",
                       "/ui/admin/users/?status=approved")
        return Response({"detail": "درخواست ثبت شد. از مدیر محلی بیمارستان خود رمز موقت بگیرید."})


# ---------- تغییرات ظاهری سامانه (تم و پس‌زمینهٔ صفحهٔ ورود) ----------
_MAX_BACKGROUND_BYTES = 3 * 1024 * 1024


def _safe_storage_delete(storage, name):
    """فایل قدیمی را پس از ذخیره موفق نسخه جدید پاک می‌کند؛ خطای storage نباید پاسخ را خراب کند."""
    if not name:
        return
    try:
        storage.delete(name)
    except OSError:
        pass


def _site_payload(s):
    return {
        "theme": s.theme,
        "themes": [{"value": v, "label": l} for v, l in SiteSettings.Theme.choices],
        "has_background": bool(s.login_background),
        "background_url": f"/api/accounts/site-settings/background/?v={int(s.updated_at.timestamp())}"
        if s.login_background else "",
    }


class SiteSettingsView(APIView):
    """خواندن برای همه (تم باید قبل از ورود هم اعمال شود)؛ تغییر فقط مدیر کل."""

    def get_permissions(self):
        if self.request.method == "GET":
            return [AllowAny()]
        return [IsApprovedActiveUser(), IsGeneralManager()]

    def get(self, request):
        return Response(_site_payload(SiteSettings.load()))

    def put(self, request):
        theme = request.data.get("theme")
        if theme not in dict(SiteSettings.Theme.choices):
            return Response({"detail": "تم نامعتبر است."}, status=400)
        s = SiteSettings.load()
        s.theme = theme
        s.save()
        log_action(request.user, "theme_change", theme, request)
        return Response(_site_payload(s))


class SiteBackgroundView(APIView):
    parser_classes = [MultiPartParser]

    def get_permissions(self):
        if self.request.method == "GET":
            return [AllowAny()]
        return [IsApprovedActiveUser(), IsGeneralManager()]

    def get(self, request):
        s = SiteSettings.load()
        if not s.login_background:
            raise Http404
        ctype = "image/jpeg" if s.login_background.name.lower().endswith((".jpg", ".jpeg")) else "image/png"
        try:
            fh = s.login_background.open("rb")
        except OSError:
            # رکورد تصویر پس‌زمینه در دیتابیس هست ولی فایلش روی دیسک نیست (مثلاً جابه‌جایی پروژه کامل نبوده)
            raise Http404
        resp = FileResponse(fh, content_type=ctype)
        resp["Cache-Control"] = "public, max-age=86400"
        return resp

    def post(self, request):
        f = request.FILES.get("image")
        if f is None:
            return Response({"detail": "تصویر را انتخاب کنید."}, status=400)
        if f.size > _MAX_BACKGROUND_BYTES:
            return Response({"detail": "حجم تصویر نباید بیشتر از ۳ مگابایت باشد."}, status=400)
        data = f.read()
        if data.startswith(_PNG_MAGIC):
            ext = ".png"
        elif data.startswith(_JPEG_MAGIC):
            ext = ".jpg"
        else:
            return Response({"detail": "فقط فایل PNG یا JPG مجاز است."}, status=400)
        s = SiteSettings.load()
        old_background_name = s.login_background.name
        background_storage = s.login_background.storage
        s.login_background.save(f"login-{_tz.now().strftime('%Y%m%d%H%M%S')}{ext}", ContentFile(data), save=True)
        if old_background_name and old_background_name != s.login_background.name:
            _safe_storage_delete(background_storage, old_background_name)
        log_action(request.user, "background_change", "آپلود تصویر جدید", request)
        return Response(_site_payload(s))

    def delete(self, request):
        s = SiteSettings.load()
        old_background_name = s.login_background.name
        background_storage = s.login_background.storage
        if old_background_name:
            s.login_background = ""
            s.save(update_fields=["login_background", "updated_at"])
            _safe_storage_delete(background_storage, old_background_name)
        log_action(request.user, "background_change", "حذف تصویر", request)
        return Response(_site_payload(s))



AUDIT_ACTION_LABELS = {
    "login_success": "ورود موفق",
    "login_failed": "ورود ناموفق",
    "logout": "خروج",
    "password_change": "تغییر رمز",
    "password_reset": "ساخت رمز موقت",
    "user_approve": "تأیید ثبت‌نام",
    "user_reject": "رد ثبت‌نام",
    "user_lock": "قفل دستی کاربر",
    "user_unlock": "باز کردن قفل کاربر",
    "user_deactivate": "غیرفعال‌سازی کاربر",
    "user_reactivate": "فعال‌سازی کاربر",
    "user_delete": "حذف کاربر",
    "theme_change": "تغییر تم",
    "background_change": "تغییر پس‌زمینهٔ ورود",
    "attachment_upload": "بارگذاری ضمیمه",
    "attachment_download": "دانلود ضمیمه",
    "attachment_delete": "حذف ضمیمه",
    "app_unlock_success": "باز شدن قفل زمانی سامانه",
    "app_unlock_failed": "تلاش ناموفق برای باز کردن قفل زمانی",
    "request_submit": "ثبت درخواست برای تأیید",
    "request_approve": "تأیید درخواست",
    "request_reject": "رد درخواست",
    "request_delete": "حذف درخواست",
}


class AuditLogView(APIView):
    """گزارش فعالیت‌ها؛ فقط مدیر کل می‌بیند."""

    permission_classes = [IsApprovedActiveUser, IsGeneralManager]

    def get(self, request):
        q = request.query_params.get("q", "").strip()
        qs = AuditLog.objects.select_related("user")
        if q:
            from django.db.models import Q
            qs = qs.filter(
                Q(action__icontains=q) | Q(detail__icontains=q) | Q(ip__icontains=q)
                | Q(user__first_name__icontains=q) | Q(user__last_name__icontains=q)
                | Q(user__national_code__icontains=q)
            )
        qs = qs[:500]
        rows = [{
            "id": r.id,
            "action": r.action,
            "action_label": AUDIT_ACTION_LABELS.get(r.action, r.action),
            "detail": r.detail,
            "ip": r.ip,
            "user_name": f"{r.user.first_name} {r.user.last_name}" if r.user_id else "—",
            "created_at": r.created_at.isoformat(),
        } for r in qs]
        return Response(rows)


class OnlineUsersView(APIView):
    """تعداد کاربران آنلاین (فعالیت در ۵ دقیقهٔ اخیر)؛ فقط مدیر کل می‌بیند."""

    permission_classes = [IsApprovedActiveUser, IsGeneralManager]
    ONLINE_WINDOW_MINUTES = 5

    def get(self, request):
        since = dj_timezone.now() - timedelta(minutes=self.ONLINE_WINDOW_MINUTES)
        count = User.objects.filter(last_seen__gte=since, is_active=True).count()
        return Response({"count": count, "window_minutes": self.ONLINE_WINDOW_MINUTES})
