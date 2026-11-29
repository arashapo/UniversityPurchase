from rest_framework.permissions import BasePermission

from organization.scope import is_general_manager, managed_hospital_ids


class IsApprovedActiveUser(BasePermission):
    """پیش‌فرض همهٔ endpointها: کاربر تأییدشده، فعال، بدون قفل و بدون رمز موقت."""

    message = "دسترسی شما فعال نیست."

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated):
            return False
        if not user.is_active:
            self.message = "حساب شما غیرفعال است."
            return False
        if user.manually_locked or user.is_login_locked():
            self.message = "حساب شما قفل است."
            return False
        if user.must_change_password and not getattr(view, "allow_during_password_change", False):
            self.message = "ابتدا باید رمز عبور خود را تغییر دهید."
            return False
        if is_general_manager(user):
            return True
        if user.approval_status != user.ApprovalStatus.APPROVED:
            self.message = "حساب شما هنوز تأیید نشده است."
            return False
        return True


class IsLocalManagerOrGeneralManager(BasePermission):
    message = "فقط مدیر محلی یا مدیر کل به این بخش دسترسی دارد."

    def has_permission(self, request, view):
        user = request.user
        return is_general_manager(user) or bool(managed_hospital_ids(user))
