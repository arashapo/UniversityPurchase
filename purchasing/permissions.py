from rest_framework.exceptions import PermissionDenied

from organization.scope import is_general_manager


def ensure_owner_or_gm(user, req):
    if req.requester_id != user.id and not is_general_manager(user):
        raise PermissionDenied("فقط ثبت‌کننده یا مدیر کل می‌تواند این درخواست را تغییر دهد.")


def can_access_attachments(user, req):
    """ثبت‌کننده، تأییدکنندگان، کارشناسان ارجاع‌شده و مدیر کل به ضمائم دسترسی دارند."""
    from .models import PurchaseApproval

    if is_general_manager(user):
        return True
    if req.requester_id == user.id:
        return True
    return (
        PurchaseApproval.objects.filter(request=req, approver=user).exists()
        or PurchaseApproval.objects.filter(request=req, referrals__expert=user).exists()
    )
