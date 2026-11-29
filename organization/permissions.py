from rest_framework.permissions import BasePermission

from .scope import is_general_manager


class IsGeneralManager(BasePermission):
    message = "فقط مدیر کل به این بخش دسترسی دارد."

    def has_permission(self, request, view):
        return is_general_manager(request.user)
