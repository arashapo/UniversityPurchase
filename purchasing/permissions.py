from rest_framework.exceptions import PermissionDenied

from organization.models import HospitalRole
from organization.scope import is_general_manager, managed_hospital_ids


def ensure_owner_or_gm(user, req):
    if req.requester_id != user.id and not is_general_manager(user):
        raise PermissionDenied("فقط ثبت‌کننده یا مدیر کل می‌تواند این درخواست را تغییر دهد.")


def can_access_attachments(user, req, *, allow_procurement_agent=True):
    """ثبت‌کننده، مدیران محدوده، تأییدکنندگان تا نوبت فعلی، کارشناسان همان دور و کارپرداز مجازند."""
    from .models import PreApprovalReview, PurchaseApproval

    if is_general_manager(user) or req.requester_id == user.id:
        return True
    if req.hospital_id in managed_hospital_ids(user):
        return True
    if (
        allow_procurement_agent
        and req.status == "approved"
        and user.is_active
        and user.approval_status == "approved"
        and HospitalRole.objects.filter(
            user=user,
            hospital_id=req.hospital_id,
            role=HospitalRole.Role.PROCUREMENT_AGENT,
            is_active=True,
        ).exists()
    ):
        return True
    current_order = (
        PurchaseApproval.objects.filter(
            request=req, cycle=req.cycle, status=PurchaseApproval.Status.PENDING
        ).order_by("order").values_list("order", flat=True).first()
    )
    approver_qs = PurchaseApproval.objects.filter(
        request=req, cycle=req.cycle, approver=user
    )
    if req.status == "approved" and approver_qs.exists():
        return True
    if current_order is not None and approver_qs.filter(order__lte=current_order).exists():
        return True
    if PreApprovalReview.objects.filter(request=req, cycle=req.cycle, reviewer=user).exists():
        pending_review_order = PreApprovalReview.objects.filter(
            request=req, cycle=req.cycle, status=PreApprovalReview.Status.PENDING
        ).order_by("order").values_list("order", flat=True).first()
        if pending_review_order is None or PreApprovalReview.objects.filter(
            request=req, cycle=req.cycle, reviewer=user, order__lte=pending_review_order
        ).exists():
            return True
    return PurchaseApproval.objects.filter(
        request=req, cycle=req.cycle, referrals__expert=user
    ).exists()
