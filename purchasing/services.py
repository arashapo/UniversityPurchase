import os
from zoneinfo import ZoneInfo

from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from organization.models import Hospital, HospitalRole, OrgUnit, UnitMembership
from organization.scope import is_general_manager
from accounts.models import User
from notifications.services import notify

from .jalali import gregorian_to_jalali
from .printing import template_snapshot
from .models import (
    ApprovalChainStep,
    ExpertReferral,
    HospitalNumberCounter,
    PurchaseApproval,
    PreApprovalReview,
    ProcurementEntry,
    PurchaseItem,
    PurchaseRequest,
)

TEHRAN = ZoneInfo("Asia/Tehran")
MIN_CHAIN_STEPS = 3
MAX_CHAIN_STEPS = 10
Status = PurchaseRequest.Status
ApprovalStatus = PurchaseApproval.Status


def can_delete(req):
    return req.status == Status.DRAFT or (
        req.status == Status.SUBMITTED and req.first_viewed_at is None
    )


def can_edit(req):
    return req.status in (Status.DRAFT, Status.RETURNED)


def next_request_number(hospital, now=None):
    local = (now or timezone.now()).astimezone(TEHRAN)
    jy, jm, _ = gregorian_to_jalali(local.year, local.month, local.day)
    with transaction.atomic():
        Hospital.objects.select_for_update().get(pk=hospital.pk)
        counter, _ = HospitalNumberCounter.objects.get_or_create(hospital=hospital, jyear=jy)
        counter.last_seq += 1
        counter.save(update_fields=["last_seq"])
    return f"{jy}{jm:02d}-{counter.last_seq:04d}"


def _replace_items(req, items):
    req.items.all().delete()
    for item in items:
        PurchaseItem.objects.create(request=req, **item)


@transaction.atomic
def create_request(*, requester, unit, subject, description, items):
    req = PurchaseRequest.objects.create(
        hospital=unit.hospital, requester=requester, unit=unit,
        subject=subject, description=description,
        print_snapshot=template_snapshot(unit.hospital),
    )
    _replace_items(req, items)
    return req


@transaction.atomic
def update_request(req, *, subject=None, description=None, unit=None, items=None):
    req = PurchaseRequest.objects.select_for_update().get(pk=req.pk)
    if not can_edit(req):
        raise ValidationError({"detail": "این درخواست در این وضعیت قابل ویرایش نیست."})
    if subject is not None:
        req.subject = subject
    if description is not None:
        req.description = description
    if unit is not None:
        req.unit = unit
        req.hospital = unit.hospital
        req.print_snapshot = template_snapshot(unit.hospital)
    req.save()
    if items is not None:
        _replace_items(req, items)
    return req


def _chain_for(hospital):
    return list(ApprovalChainStep.objects.filter(hospital=hospital).order_by("order").select_related("approver"))


@transaction.atomic
def submit_request(req):
    req = PurchaseRequest.objects.select_for_update().get(pk=req.pk)
    if not can_edit(req):
        raise ValidationError({"detail": "این درخواست در این وضعیت قابل ثبت نیست."})
    if not req.items.exists():
        raise ValidationError({"items": "حداقل یک قلم لازم است."})
    chain = _chain_for(req.hospital)
    if not MIN_CHAIN_STEPS <= len(chain) <= MAX_CHAIN_STEPS:
        raise ValidationError({"detail": f"گردش تأیید هر بیمارستان باید بین {MIN_CHAIN_STEPS} تا {MAX_CHAIN_STEPS} تأییدکننده داشته باشد."})
    unavailable = [
        step for step in chain
        if (
            not step.approver.is_active
            or step.approver.approval_status != "approved"
            or not step.approver.has_valid_signature()
        )
    ]
    if unavailable:
        raise ValidationError({"detail": "همهٔ تأییدکنندگان گردش باید فعال، تأییدشده و دارای فایل امضای معتبر باشند."})
    if req.status == Status.DRAFT:
        req.number = next_request_number(req.hospital)
        if not req.print_snapshot:
            req.print_snapshot = template_snapshot(req.hospital)
    if not req.requester.has_valid_signature():
        raise ValidationError({"detail": "فایل امضای شما در سامانه پیدا نشد. لطفاً برای ادامه کار، امضای خود را مجدداً ثبت کنید."})
    now = timezone.now()
    req.cycle += 1
    req.status = Status.SUBMITTED
    req.submitted_at = now
    req.save()
    # امضای ثبت‌کننده اولین امضای زیر برگه است؛ هر بار ارسال یک امضای تازه ثبت می‌شود
    requester_sig = PurchaseApproval.objects.create(
        request=req, cycle=req.cycle, order=0, approver=req.requester,
        label="ثبت‌کننده", status=ApprovalStatus.APPROVED, signed_at=now, decided_at=now,
    )
    _snapshot_signature(requester_sig, req.requester, f"{req.pk}-{req.cycle}-0")
    for step in chain:
        PurchaseApproval.objects.create(
            request=req, cycle=req.cycle, order=step.order,
            approver=step.approver, label=step.label,
        )
    notify(chain[0].approver, f"درخواست «{req.subject}» منتظر تأیید شماست.", f"/ui/requests/view/?id={req.pk}")
    return req


def _snapshot_signature(appr, user, base):
    user.signature.open("rb")
    data = user.signature.read()
    user.signature.close()
    ext = os.path.splitext(user.signature.name)[1] or ".png"
    appr.signature.save(f"{base}{ext}", ContentFile(data), save=True)


def _current_approval(req):
    return req.approvals.filter(cycle=req.cycle, status=ApprovalStatus.PENDING).order_by("order").first()


def _ensure_current_approver(req, user):
    if req.status != Status.SUBMITTED:
        raise ValidationError({"detail": "این درخواست در مرحلهٔ تأیید نیست."})
    appr = _current_approval(req)
    if appr is None:
        raise ValidationError({"detail": "مرحلهٔ فعالی برای این درخواست وجود ندارد."})
    if appr.approver_id != user.id:
        raise PermissionDenied("نوبت تأیید این درخواست با شما نیست.")
    return appr


@transaction.atomic
def approve_step(req, user, comment=""):
    req = PurchaseRequest.objects.select_for_update().get(pk=req.pk)
    appr = _ensure_current_approver(req, user)
    if appr.order == 1 and req.pre_reviews.filter(cycle=req.cycle, status=PreApprovalReview.Status.PENDING).exists():
        raise ValidationError({"detail": "ابتدا باید همهٔ بررسی‌کنندگان انتخاب‌شده به‌ترتیب امضا کنند."})
    if not user.has_valid_signature():
        raise ValidationError({"detail": "فایل امضای شما در سامانه پیدا نشد. لطفاً برای ادامه کار، امضای خود را مجدداً ثبت کنید."})
    user.signature.open("rb")
    data = user.signature.read()
    user.signature.close()
    ext = os.path.splitext(user.signature.name)[1] or ".png"
    # امضا کپی ثابت روی این مرحله می‌شود؛ تغییر امضای کاربر در آینده آن را تغییر نمی‌دهد
    appr.signature.save(f"{req.pk}-{req.cycle}-{appr.order}{ext}", ContentFile(data), save=False)
    now = timezone.now()
    appr.status = ApprovalStatus.APPROVED
    appr.comment = comment
    appr.signed_at = now
    appr.decided_at = now
    appr.save()
    last_order = (
        req.approvals.filter(cycle=req.cycle).order_by("-order").values_list("order", flat=True).first()
    )
    link = f"/ui/requests/view/?id={req.pk}"
    if appr.order == last_order:
        req.status = Status.APPROVED
        req.save(update_fields=["status", "updated_at"])
        notify(req.requester, f"درخواست «{req.subject}» تأیید نهایی شد.", link)
        purchaser_ids = HospitalRole.objects.filter(
            hospital=req.hospital,
            role=HospitalRole.Role.PROCUREMENT_AGENT,
            is_active=True,
            user__is_active=True,
            user__approval_status=User.ApprovalStatus.APPROVED,
        ).values_list("user_id", flat=True).distinct()
        for buyer in User.objects.filter(pk__in=purchaser_ids):
            notify(buyer, f"درخواست «{req.subject}» برای کارپردازی آماده است.", link)
    else:
        nxt = _current_approval(req)
        if nxt is not None:
            notify(nxt.approver, f"درخواست «{req.subject}» منتظر تأیید شماست.", link)
    return req


@transaction.atomic
def select_pre_reviewers(req, user, reviewer_ids):
    req = PurchaseRequest.objects.select_for_update().get(pk=req.pk)
    appr = _ensure_current_approver(req, user)
    if appr.order != 1:
        raise PermissionDenied("فقط تأییدکنندهٔ اول می‌تواند بررسی‌کنندهٔ اولیه انتخاب کند.")
    if req.pre_reviews.filter(cycle=req.cycle).exists():
        raise ValidationError({"detail": "فهرست بررسی‌کنندگان این درخواست قبلاً ثبت شده است."})
    if len(reviewer_ids) > 10 or len(set(reviewer_ids)) != len(reviewer_ids):
        raise ValidationError({"reviewers": "حداکثر ۱۰ نفر و بدون انتخاب تکراری مجاز است."})
    chain = {x.approver_id: x.order for x in req.approvals.filter(cycle=req.cycle, order__gt=0)}
    selected = list(User.objects.filter(
        pk__in=reviewer_ids, hospital=req.hospital, is_active=True,
        approval_status=User.ApprovalStatus.APPROVED,
        approved_role=User.RequestedRole.NORMAL_USER,
    ))
    by_id = {u.pk: u for u in selected}
    for uid in reviewer_ids:
        if uid in chain:
            raise ValidationError({"reviewers": f"{by_id.get(uid).first_name if uid in by_id else 'این کاربر'} در مرحلهٔ {chain[uid]} گردش اصلی امضا دارد و نمی‌تواند بررسی‌کننده باشد."})
        if uid not in by_id:
            raise ValidationError({"reviewers": "همهٔ افراد باید کاربر عادیِ فعال و تأییدشدهٔ همین بیمارستان باشند."})
        if not by_id[uid].has_valid_signature():
            raise ValidationError({"reviewers": f"{by_id[uid].first_name} {by_id[uid].last_name} هنوز امضای معتبر ثبت نکرده است."})
    for order, uid in enumerate(reviewer_ids, start=1):
        review = PreApprovalReview.objects.create(
            request=req, cycle=req.cycle, order=order,
            reviewer=by_id[uid], selected_by=user,
        )
    if reviewer_ids:
        first = PreApprovalReview.objects.filter(request=req, cycle=req.cycle, order=1).select_related("reviewer").first()
        notify(first.reviewer, f"درخواست «{req.subject}» برای بررسی و امضای شما ارسال شد.", f"/ui/requests/view/?id={req.pk}")
    return req


@transaction.atomic
def sign_pre_review(req, user):
    req = PurchaseRequest.objects.select_for_update().get(pk=req.pk)
    if req.status != Status.SUBMITTED:
        raise ValidationError({"detail": "این درخواست در مرحلهٔ بررسی نیست."})
    review = req.pre_reviews.filter(cycle=req.cycle, status=PreApprovalReview.Status.PENDING).order_by("order").first()
    if review is None or review.reviewer_id != user.id:
        raise PermissionDenied("نوبت بررسی این درخواست با شما نیست.")
    if not user.has_valid_signature():
        raise ValidationError({"detail": "برای امضا ابتدا فایل امضای معتبر خود را در سامانه ثبت کنید."})
    user.signature.open("rb")
    data = user.signature.read()
    user.signature.close()
    ext = os.path.splitext(user.signature.name)[1] or ".png"
    review.signature.save(f"{req.pk}-{req.cycle}-pre-{review.order}{ext}", ContentFile(data), save=False)
    review.status = PreApprovalReview.Status.APPROVED
    review.signed_at = timezone.now()
    review.save(update_fields=["signature", "status", "signed_at"])
    nxt = req.pre_reviews.filter(cycle=req.cycle, status=PreApprovalReview.Status.PENDING).order_by("order").select_related("reviewer").first()
    link = f"/ui/requests/view/?id={req.pk}"
    if nxt:
        notify(nxt.reviewer, f"درخواست «{req.subject}» برای بررسی و امضای شما ارسال شد.", link)
    else:
        first = req.approvals.filter(cycle=req.cycle, order=1).select_related("approver").first()
        if first:
            notify(first.approver, f"همهٔ بررسی‌کنندگان درخواست «{req.subject}» امضا کردند؛ اکنون نوبت تأیید شماست.", link)
    return req


@transaction.atomic
def reject_step(req, user, reason):
    req = PurchaseRequest.objects.select_for_update().get(pk=req.pk)
    appr = _ensure_current_approver(req, user)
    if not reason or not reason.strip():
        raise ValidationError({"reason": "علت مخالفت الزامی است."})
    now = timezone.now()
    appr.status = ApprovalStatus.REJECTED
    appr.comment = reason
    appr.decided_at = now
    appr.save()
    req.approvals.filter(cycle=req.cycle, status=ApprovalStatus.PENDING).update(
        status=ApprovalStatus.CANCELLED
    )
    req.pre_reviews.filter(cycle=req.cycle, status=PreApprovalReview.Status.PENDING).update(
        status=PreApprovalReview.Status.CANCELLED
    )
    req.status = Status.RETURNED
    req.save(update_fields=["status", "updated_at"])
    notify(req.requester, f"درخواست «{req.subject}» برگشت خورد: {reason}", f"/ui/requests/view/?id={req.pk}")
    return req


def _descendant_unit_ids(unit_ids):
    result = set()
    frontier = set(unit_ids)
    while frontier:
        children = set(OrgUnit.objects.filter(parent_id__in=frontier).values_list("id", flat=True)) - result
        result |= children
        frontier = children
    return result


@transaction.atomic
def refer_step(req, user, expert, note=""):
    req = PurchaseRequest.objects.select_for_update().get(pk=req.pk)
    appr = _ensure_current_approver(req, user)
    if not expert.is_active or expert.approval_status != User.ApprovalStatus.APPROVED:
        raise ValidationError({"expert": "کارشناس باید کاربر فعال و تأییدشده باشد."})
    my_units = list(UnitMembership.objects.filter(user=user, is_active=True).values_list("unit_id", flat=True))
    targets = _descendant_unit_ids(my_units)
    if not UnitMembership.objects.filter(user=expert, unit_id__in=targets, is_active=True).exists():
        raise ValidationError({"expert": "کارشناس باید عضو یکی از واحدهای زیرمجموعهٔ شما باشد."})
    referral = ExpertReferral.objects.create(approval=appr, expert=expert, referred_by=user, note=note)
    notify(expert, f"یک درخواست برای نظر تخصصی به شما ارجاع شده: «{req.subject}».", f"/ui/requests/view/?id={req.pk}")
    return referral


@transaction.atomic
def answer_referral(referral, user, opinion):
    referral = ExpertReferral.objects.select_for_update().select_related("approval__request").get(pk=referral.pk)
    if referral.expert_id != user.id:
        raise PermissionDenied("این ارجاع برای شما نیست.")
    if referral.approval.cycle != referral.approval.request.cycle:
        raise ValidationError({"detail": "این ارجاع متعلق به دور قبلی گردش است و دیگر فعال نیست."})
    if referral.status == ExpertReferral.Status.ANSWERED:
        raise ValidationError({"detail": "به این ارجاع قبلاً پاسخ داده شده است."})
    if not opinion or not opinion.strip():
        raise ValidationError({"opinion": "نظر تخصصی الزامی است."})
    referral.opinion = opinion
    referral.status = ExpertReferral.Status.ANSWERED
    referral.answered_at = timezone.now()
    referral.save()
    notify(referral.referred_by, f"کارشناس به ارجاع «{referral.approval.request.subject}» پاسخ داد.",
           f"/ui/requests/view/?id={referral.approval.request_id}")
    return referral


@transaction.atomic
def mark_first_view(req, user):
    req = PurchaseRequest.objects.select_for_update().get(pk=req.pk)
    if req.status == Status.SUBMITTED and req.first_viewed_at is None:
        first = req.approvals.filter(cycle=req.cycle, order=1).first()
        if first and first.approver_id == user.id:
            req.first_viewed_at = timezone.now()
            req.save(update_fields=["first_viewed_at"])


@transaction.atomic
def delete_request(req):
    req = PurchaseRequest.objects.select_for_update().get(pk=req.pk)
    if not can_delete(req):
        raise ValidationError({"detail": "این درخواست دیگر قابل حذف نیست."})
    req.delete()


@transaction.atomic
def replace_chain(hospital, steps):
    hospital = Hospital.objects.select_for_update().get(pk=hospital.pk)
    if not MIN_CHAIN_STEPS <= len(steps) <= MAX_CHAIN_STEPS:
        raise ValidationError({"steps": f"گردش تأیید باید بین {MIN_CHAIN_STEPS} تا {MAX_CHAIN_STEPS} تأییدکننده داشته باشد."})
    approvers = [s["approver"] for s in steps]
    if len({a.pk for a in approvers}) != len(approvers):
        raise ValidationError({"steps": "یک نفر نمی‌تواند در دو مرحله باشد."})
    for a in approvers:
        if a.hospital_id != hospital.pk or not a.is_active or a.approval_status != "approved":
            raise ValidationError({"steps": f"{a.first_name} {a.last_name} باید کاربر تأییدشدهٔ همین بیمارستان باشد."})
    ApprovalChainStep.objects.filter(hospital=hospital).delete()
    for i, s in enumerate(steps, start=1):
        ApprovalChainStep.objects.create(
            hospital=hospital, order=i, approver=s["approver"], label=s.get("label", ""),
        )


PROCUREMENT_STATUS_BY_KIND = {
    "purchase_status": "purchased",
    "supply_status": "supplied",
    "delivery_partial": "delivered_partial",
    "delivery_full": "delivered_full",
}


def can_procure(user, req):
    if is_general_manager(user):
        return True
    return (
        user.is_active
        and user.approval_status == User.ApprovalStatus.APPROVED
        and HospitalRole.objects.filter(
            user=user, hospital_id=req.hospital_id,
            role=HospitalRole.Role.PROCUREMENT_AGENT, is_active=True,
        ).exists()
    )


@transaction.atomic
def add_procurement_entry(req, user, kind, text="", percent=None, status=""):
    req = PurchaseRequest.objects.select_for_update().get(pk=req.pk)
    if req.status != Status.APPROVED:
        raise ValidationError({"detail": "این درخواست هنوز تأیید نهایی نشده است."})
    if not can_procure(user, req):
        raise PermissionDenied("فقط کارپرداز همین بیمارستان می‌تواند این بخش را ثبت کند.")
    if req.procurement_status == "delivered_full" and kind not in ("note", "workflow_status"):
        raise ValidationError({"detail": "تحویل این درخواست کامل شده است؛ فقط یادداشت یا اصلاح وضعیت مجاز است."})
    if kind == "progress":
        if percent is None:
            raise ValidationError({"percent": "درصد پیشرفت را وارد کنید."})
        req.progress_percent = percent
    if kind == "note" and not (text or "").strip():
        raise ValidationError({"text": "متن یادداشت الزامی است."})
    if kind == "workflow_status":
        allowed_statuses = {"under_review", "in_progress", "no_budget", "purchased", "delivered_full"}
        if status not in allowed_statuses:
            raise ValidationError({"status": "وضعیت انتخاب‌شده معتبر نیست."})
        req.procurement_status = status
        if status == "delivered_full":
            req.progress_percent = 100
            req.completed_at = timezone.now()
        else:
            req.completed_at = None
    if kind in PROCUREMENT_STATUS_BY_KIND:
        req.procurement_status = PROCUREMENT_STATUS_BY_KIND[kind]
    if kind == "delivery_full":
        req.progress_percent = 100
        req.completed_at = timezone.now()
    entry = ProcurementEntry.objects.create(
        request=req, author=user, kind=kind, text=text or "",
        status=status if kind == "workflow_status" else (req.procurement_status if kind in PROCUREMENT_STATUS_BY_KIND else ""),
        percent=percent if kind == "progress" else None,
    )
    req.save(update_fields=["procurement_status", "progress_percent", "completed_at", "updated_at"])
    notify(req.requester, f"وضعیت کارپردازی «{req.subject}» به‌روز شد.", f"/ui/requests/view/?id={req.pk}")
    return entry
