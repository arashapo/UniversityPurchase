from rest_framework.exceptions import PermissionDenied

from organization.scope import is_general_manager


def ensure_owner_or_gm(user, req):
    if req.requester_id != user.id and not is_general_manager(user):
        raise PermissionDenied("فقط ثبت‌کننده یا مدیر کل می‌تواند این درخواست را تغییر دهد.")


def can_access_attachments(user, req):
    """ثبت‌کننده، مدیران محدوده، تأییدکنندهٔ نوبت فعلی، کارشناسان همان دور و کارپرداز مجازند."""
    from .models import PurchaseApproval

    if is_general_manager(user):
        return True
    if req.requester_id == user.id:
        return True
    if req.hospital_id in __import__("organization.scope", fromlist=["managed_hospital_ids"]).managed_hospital_ids(user):
        return True
    if (
        req.status == "approved"
        and user.approved_role == "purchaser"
        and user.hospital_id == req.hospital_id
    ):
        return True
    current_approver_id = (
        PurchaseApproval.objects.filter(
            request=req, cycle=req.cycle, status=PurchaseApproval.Status.PENDING
        ).order_by("order").values_list("approver_id", flat=True).first()
    )
    return (
        current_approver_id == user.id
        or PurchaseApproval.objects.filter(
            request=req, cycle=req.cycle, referrals__expert=user
        ).exists()
    )
