from rest_framework import serializers

from accounts.models import User
from organization.models import OrgUnit, UnitMembership

from .models import (
    ApprovalChainStep,
    PrintTemplate,
    ProcurementEntry,
    PurchaseApproval,
    PreApprovalReview,
    PurchaseItem,
    PurchaseRequest,
)


def _full_name(u):
    return f"{u.first_name} {u.last_name}"


class PurchaseItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = PurchaseItem
        fields = ["id", "name", "quantity", "unit_of_measure", "description"]
        read_only_fields = ["id"]

    def validate_quantity(self, value):
        if value <= 0:
            raise serializers.ValidationError("تعداد باید بیشتر از صفر باشد.")
        return value


class ApprovalSerializer(serializers.ModelSerializer):
    approver_name = serializers.SerializerMethodField()
    has_signature = serializers.SerializerMethodField()
    signature_url = serializers.SerializerMethodField()
    referrals = serializers.SerializerMethodField()

    class Meta:
        model = PurchaseApproval
        fields = [
            "id", "cycle", "order", "label", "approver", "approver_name", "status", "comment",
            "signed_at", "decided_at", "has_signature", "signature_url", "referrals",
        ]

    def get_approver_name(self, obj):
        return _full_name(obj.approver)

    def get_has_signature(self, obj):
        return bool(obj.signature)

    def get_signature_url(self, obj):
        return f"/api/purchasing/approvals/{obj.pk}/signature/" if obj.signature else None

    def get_referrals(self, obj):
        return [
            {"id": r.id, "expert": r.expert_id, "expert_name": _full_name(r.expert), "status": r.status,
             "note": r.note, "opinion": r.opinion}
            for r in obj.referrals.select_related("expert")
        ]


class ProcurementEntrySerializer(serializers.ModelSerializer):
    author_name = serializers.SerializerMethodField()
    kind_label = serializers.SerializerMethodField()

    class Meta:
        model = ProcurementEntry
        fields = ["id", "kind", "kind_label", "author_name", "text", "status", "percent", "created_at"]

    def get_author_name(self, obj):
        return _full_name(obj.author)

    def get_kind_label(self, obj):
        return obj.get_kind_display()


class ProcurementInputSerializer(serializers.Serializer):
    STATUSES = (
        ("under_review", "درخواست در حال بررسی است"),
        ("in_progress", "درخواست در حال خریداری است"),
        ("no_budget", "درخواست بودجه کافی ندارد"),
        ("purchased", "درخواست خریداری شد"),
        ("delivered_full", "درخواست خریداری و به انبار تحویل شده است"),
    )
    kind = serializers.ChoiceField(choices=ProcurementEntry.Kind.choices)
    status = serializers.ChoiceField(choices=STATUSES, required=False)
    text = serializers.CharField(max_length=2000, required=False, allow_blank=True, default="")
    percent = serializers.IntegerField(min_value=0, max_value=100, required=False, allow_null=True, default=None)

    def validate(self, attrs):
        if attrs["kind"] == ProcurementEntry.Kind.WORKFLOW_STATUS:
            if not attrs.get("status"):
                raise serializers.ValidationError({"status": "وضعیت جدید را انتخاب کنید."})
            if not attrs.get("text", "").strip():
                raise serializers.ValidationError({"text": "توضیحات تغییر وضعیت الزامی است."})
        return attrs


class PurchaseRequestSerializer(serializers.ModelSerializer):
    items = PurchaseItemSerializer(many=True, required=False)
    unit = serializers.PrimaryKeyRelatedField(queryset=OrgUnit.objects.filter(is_active=True))
    hospital_name = serializers.CharField(source="hospital.name", read_only=True)
    unit_name = serializers.CharField(source="unit.name", read_only=True)
    requester_name = serializers.SerializerMethodField()
    approvals = serializers.SerializerMethodField()
    procurement_entries = serializers.SerializerMethodField()
    pre_reviews = serializers.SerializerMethodField()
    signatures = serializers.SerializerMethodField()

    class Meta:
        model = PurchaseRequest
        fields = [
            "id", "number", "hospital_name", "hospital", "unit", "unit_name", "requester", "requester_name", "subject",
            "description", "status", "cycle", "submitted_at", "items", "approvals",
            "procurement_status", "progress_percent", "completed_at", "procurement_entries", "pre_reviews", "signatures", "created_at",
        ]
        read_only_fields = ["id", "number", "status", "cycle", "submitted_at", "created_at", "hospital", "requester"]

    def get_requester_name(self, obj):
        return _full_name(obj.requester)

    def get_approvals(self, obj):
        qs = obj.approvals.filter(cycle=obj.cycle).select_related("approver")
        return ApprovalSerializer(qs, many=True).data

    def get_procurement_entries(self, obj):
        return ProcurementEntrySerializer(obj.procurement_entries.select_related("author"), many=True).data

    def get_pre_reviews(self, obj):
        return [{
            "id": r.id, "cycle": r.cycle, "order": r.order,
            "reviewer": r.reviewer_id,
            "reviewer_name": _full_name(r.reviewer),
            "status": r.status,
            "signature_url": f"/api/purchasing/pre-reviews/{r.pk}/signature/" if r.signature else None,
        } for r in obj.pre_reviews.filter(cycle=obj.cycle).select_related("reviewer")]

    def get_signatures(self, obj):
        rows = []
        for a in obj.approvals.filter(cycle=obj.cycle).select_related("approver"):
            rows.append({
                "id": f"a-{a.pk}", "signature_url": f"/api/purchasing/approvals/{a.pk}/signature/" if a.signature else None,
                "name": _full_name(a.approver),
                "label": "ثبت‌کننده" if a.order == 0 else (a.label or f"مرحلهٔ {a.order}"),
                "status": a.status, "signed_at": a.signed_at,
                "phase": 2, "order": a.order,
            })
        for r in obj.pre_reviews.filter(cycle=obj.cycle).select_related("reviewer"):
            rows.append({
                "id": f"r-{r.pk}", "signature_url": f"/api/purchasing/pre-reviews/{r.pk}/signature/" if r.signature else None,
                "name": _full_name(r.reviewer), "label": f"بررسی اولیه {r.order}",
                "status": r.status, "signed_at": r.signed_at,
                "phase": 1, "order": r.order,
            })
        rows.sort(key=lambda x: (0, x["signed_at"].isoformat()) if x["signed_at"] else (1, x["phase"], x["order"]))
        for row in rows:
            row.pop("signed_at", None)
            row.pop("phase", None)
            row.pop("order", None)
        return rows

    def validate_unit(self, unit):
        user = self.context["request"].user
        if not UnitMembership.objects.filter(user=user, unit=unit, is_active=True).exists():
            raise serializers.ValidationError("واحد انتخابی جزو واحدهای شما نیست.")
        return unit


class RejectInputSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500)


class ApproveInputSerializer(serializers.Serializer):
    comment = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class ReferInputSerializer(serializers.Serializer):
    expert = serializers.PrimaryKeyRelatedField(queryset=User.objects.filter(approval_status="approved"))
    note = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class AnswerReferralInputSerializer(serializers.Serializer):
    referral = serializers.IntegerField()
    opinion = serializers.CharField(max_length=2000)


class PreReviewSelectionSerializer(serializers.Serializer):
    reviewers = serializers.ListField(
        child=serializers.IntegerField(min_value=1), allow_empty=True, max_length=10
    )


class ChainStepInputSerializer(serializers.Serializer):
    approver = serializers.PrimaryKeyRelatedField(queryset=User.objects.all())
    label = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")


class ChainInputSerializer(serializers.Serializer):
    steps = ChainStepInputSerializer(many=True)


class ChainStepSerializer(serializers.ModelSerializer):
    approver_name = serializers.SerializerMethodField()

    class Meta:
        model = ApprovalChainStep
        fields = ["order", "label", "approver", "approver_name"]

    def get_approver_name(self, obj):
        return _full_name(obj.approver)


class PrintTemplateSerializer(serializers.ModelSerializer):
    has_logo = serializers.SerializerMethodField()

    class Meta:
        model = PrintTemplate
        fields = ["hospital_name", "header_text", "footer_text", "store_title", "accounting_title", "has_logo"]

    def get_has_logo(self, obj):
        return bool(obj.logo)


from .models import PurchaseAttachment  # noqa: E402


class PurchaseAttachmentSerializer(serializers.ModelSerializer):
    uploaded_by_name = serializers.SerializerMethodField()

    def get_uploaded_by_name(self, obj):
        return f"{obj.uploaded_by.first_name} {obj.uploaded_by.last_name}" if obj.uploaded_by_id else ""

    class Meta:
        model = PurchaseAttachment
        fields = ["id", "original_name", "content_type", "size", "uploaded_by", "uploaded_by_name", "created_at"]
        read_only_fields = fields
