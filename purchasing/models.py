import uuid
from pathlib import Path

from django.conf import settings
from django.db import models
from django.db.models import Q


class PurchaseRequest(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "پیش‌نویس"
        SUBMITTED = "submitted", "در گردش تأیید"
        RETURNED = "returned", "برگشتی"
        APPROVED = "approved", "تأییدشده"

    hospital = models.ForeignKey(
        "organization.Hospital", on_delete=models.PROTECT, related_name="purchase_requests"
    )
    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="purchase_requests"
    )
    unit = models.ForeignKey(
        "organization.OrgUnit", on_delete=models.PROTECT, related_name="purchase_requests"
    )
    number = models.CharField(max_length=20, blank=True, default="")
    subject = models.CharField(max_length=200)
    description = models.TextField(blank=True, default="")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    cycle = models.PositiveIntegerField(default=0)
    print_snapshot = models.JSONField(default=dict, blank=True)
    procurement_status = models.CharField(max_length=20, blank=True, default="")
    progress_percent = models.PositiveSmallIntegerField(default=0)
    completed_at = models.DateTimeField(null=True, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    first_viewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["hospital", "number"],
                condition=~Q(number=""),
                name="unique_request_number_per_hospital",
            ),
        ]

    def __str__(self):
        return self.number or f"پیش‌نویس {self.pk}"


class PurchaseItem(models.Model):
    request = models.ForeignKey(PurchaseRequest, on_delete=models.CASCADE, related_name="items")
    name = models.CharField(max_length=200)
    quantity = models.DecimalField(max_digits=12, decimal_places=2)
    unit_of_measure = models.CharField(max_length=50)
    description = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["id"]


class HospitalNumberCounter(models.Model):
    hospital = models.ForeignKey("organization.Hospital", on_delete=models.PROTECT)
    jyear = models.PositiveSmallIntegerField()
    last_seq = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["hospital", "jyear"], name="unique_counter_per_hospital_year"),
        ]


class ApprovalChainStep(models.Model):
    """گردش تأیید هر بیمارستان؛ مدیر محلی بین سه تا ده تأییدکننده تعریف می‌کند."""

    hospital = models.ForeignKey("organization.Hospital", on_delete=models.PROTECT, related_name="chain_steps")
    order = models.PositiveSmallIntegerField()
    approver = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="chain_steps"
    )
    label = models.CharField(max_length=100, blank=True, default="")

    class Meta:
        ordering = ["order"]
        constraints = [
            models.UniqueConstraint(fields=["hospital", "order"], name="unique_chain_order_per_hospital"),
        ]


class PurchaseApproval(models.Model):
    """یک مرحلهٔ تأیید برای یک دور گردش (cycle). سوابق حذف نمی‌شوند."""

    class Status(models.TextChoices):
        PENDING = "pending", "در انتظار"
        APPROVED = "approved", "تأیید شده"
        REJECTED = "rejected", "رد شده"
        CANCELLED = "cancelled", "لغو شده"

    request = models.ForeignKey(PurchaseRequest, on_delete=models.CASCADE, related_name="approvals")
    cycle = models.PositiveIntegerField()
    order = models.PositiveSmallIntegerField()
    approver = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="purchase_approvals"
    )
    label = models.CharField(max_length=100, blank=True, default="")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    comment = models.TextField(blank=True, default="")
    signature = models.FileField(upload_to="approval_signatures/", blank=True, default="")
    signed_at = models.DateTimeField(null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["cycle", "order"]
        constraints = [
            models.UniqueConstraint(fields=["request", "cycle", "order"], name="unique_step_per_cycle"),
        ]


class PreApprovalReview(models.Model):
    """بررسی و امضای تخصصیِ متوالی پیش از امضای تأییدکنندهٔ اول."""

    class Status(models.TextChoices):
        PENDING = "pending", "در انتظار"
        APPROVED = "approved", "امضا شد"
        CANCELLED = "cancelled", "لغو شد"

    request = models.ForeignKey(
        PurchaseRequest, on_delete=models.CASCADE, related_name="pre_reviews"
    )
    cycle = models.PositiveIntegerField()
    order = models.PositiveSmallIntegerField()
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="pre_approval_reviews"
    )
    selected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="selected_pre_reviews"
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    signature = models.FileField(upload_to="pre_review_signatures/", blank=True, default="")
    signed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["cycle", "order"]
        constraints = [
            models.UniqueConstraint(
                fields=["request", "cycle", "order"], name="unique_pre_review_order"
            ),
        ]


class ExpertReferral(models.Model):
    """ارجاع تخصصی: کارشناس نظر می‌دهد و نظرش به تأییدکنندهٔ ارجاع‌دهنده برمی‌گردد."""

    class Status(models.TextChoices):
        PENDING = "pending", "در انتظار نظر"
        ANSWERED = "answered", "پاسخ داده شد"

    approval = models.ForeignKey(PurchaseApproval, on_delete=models.CASCADE, related_name="referrals")
    expert = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="expert_referrals"
    )
    referred_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="made_referrals"
    )
    note = models.TextField(blank=True, default="")
    opinion = models.TextField(blank=True, default="")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    answered_at = models.DateTimeField(null=True, blank=True)


class PrintTemplate(models.Model):
    """قالب چاپ هر بیمارستان؛ مدیران همان بیمارستان ویرایشش می‌کنند."""

    hospital = models.OneToOneField(
        "organization.Hospital", on_delete=models.CASCADE, related_name="print_template"
    )
    hospital_name = models.CharField(max_length=200, blank=True, default="")
    header_text = models.TextField(blank=True, default="")
    footer_text = models.TextField(blank=True, default="")
    store_title = models.CharField(max_length=100, default="نسخه انبار")
    accounting_title = models.CharField(max_length=100, default="نسخه حسابداری")
    logo = models.FileField(upload_to="print_logos/", blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)


class ProcurementEntry(models.Model):
    """ثبت‌های کارپردازی؛ هر وضعیت یا یادداشت یک ردیف است و حذف نمی‌شود."""

    class Kind(models.TextChoices):
        WORKFLOW_STATUS = "workflow_status", "وضعیت گردش کارپردازی"
        PURCHASE_STATUS = "purchase_status", "وضعیت خرید"
        SUPPLY_STATUS = "supply_status", "وضعیت تأمین کالا"
        PROGRESS = "progress", "میزان پیشرفت"
        DELIVERY_PARTIAL = "delivery_partial", "تحویل جزئی"
        DELIVERY_FULL = "delivery_full", "تحویل کامل"
        NOTE = "note", "یادداشت کارپردازی"

    request = models.ForeignKey(PurchaseRequest, on_delete=models.CASCADE, related_name="procurement_entries")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="procurement_entries"
    )
    kind = models.CharField(max_length=20, choices=Kind.choices)
    text = models.TextField(blank=True, default="")
    status = models.CharField(max_length=20, blank=True, default="")
    percent = models.PositiveSmallIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]


def attachment_upload_path(instance, filename):
    """نام فایل روی دیسک تصادفی و غیرقابل‌حدس است؛ نام اصلی فقط در دیتابیس نگه داشته می‌شود."""
    ext = Path(filename).suffix.lower()[:10]
    return f"request_attachments/{instance.request_id}/{uuid.uuid4().hex}{ext}"


class PurchaseAttachment(models.Model):
    """فایل ضمیمهٔ یک درخواست (عکس، PDF، اکسل یا ورد)."""

    request = models.ForeignKey(PurchaseRequest, on_delete=models.CASCADE, related_name="attachments")
    file = models.FileField(upload_to=attachment_upload_path, max_length=300)
    original_name = models.CharField(max_length=255)
    content_type = models.CharField(max_length=100, blank=True, default="")
    size = models.PositiveIntegerField(default=0)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="request_attachments"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
