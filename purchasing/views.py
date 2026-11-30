from django.core.files.base import ContentFile
from django.utils import timezone as dj_timezone
from rest_framework.parsers import MultiPartParser
from django.db.models import F, OuterRef, Q, Subquery
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import viewsets
from rest_framework.permissions import BasePermission
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from accounts.permissions import IsApprovedActiveUser, IsLocalManagerOrGeneralManager
from organization.models import Hospital, HospitalRole, UnitMembership
from organization.scope import can_manage_hospital, is_general_manager, managed_hospital_ids

from . import printing, reports, services
from .models import (
    ApprovalChainStep,
    ExpertReferral,
    PrintTemplate,
    PurchaseApproval,
    PreApprovalReview,
    PurchaseAttachment,
    PurchaseRequest,
)
from .permissions import can_access_attachments, ensure_owner_or_gm
from .serializers import (
    PurchaseAttachmentSerializer,
    AnswerReferralInputSerializer,
    ApproveInputSerializer,
    ChainInputSerializer,
    ChainStepSerializer,
    PrintTemplateSerializer,
    ProcurementInputSerializer,
    PurchaseRequestSerializer,
    ReferInputSerializer,
    RejectInputSerializer,
    PreReviewSelectionSerializer,
)


class PurchaseRequestViewSet(viewsets.ModelViewSet):
    serializer_class = PurchaseRequestSerializer

    def get_queryset(self):
        user = self.request.user
        qs = PurchaseRequest.objects.select_related("hospital", "unit", "requester").prefetch_related("items")
        if is_general_manager(user):
            return qs.order_by("-created_at")
        first_pending_order = Subquery(
            PurchaseApproval.objects.filter(
                request_id=OuterRef("pk"),
                cycle=OuterRef("cycle"),
                status=PurchaseApproval.Status.PENDING,
            ).order_by("order").values("order")[:1]
        )
        approver_access = (
            Q(approvals__approver=user, approvals__cycle=F("cycle"))
            & (Q(status=PurchaseRequest.Status.APPROVED) | Q(approvals__order__lte=first_pending_order))
        )
        first_pending_review_order = Subquery(
            PreApprovalReview.objects.filter(
                request_id=OuterRef("pk"), cycle=OuterRef("cycle"),
                status=PreApprovalReview.Status.PENDING,
            ).order_by("order").values("order")[:1]
        )
        reviewer_access = (
            Q(pre_reviews__reviewer=user, pre_reviews__cycle=F("cycle"))
            & Q(pre_reviews__order__lte=first_pending_review_order)
        )
        visible = (
            Q(requester=user)
            | Q(hospital_id__in=managed_hospital_ids(user))
            | approver_access
            | reviewer_access
            | Q(approvals__referrals__expert=user, approvals__cycle=F("cycle"))
        )
        purchaser_hospital_ids = HospitalRole.objects.filter(
            user=user, role=HospitalRole.Role.PROCUREMENT_AGENT, is_active=True
        ).values("hospital_id")
        visible |= Q(hospital_id__in=purchaser_hospital_ids, status="approved")
        # Detail actions still fetch the object so service-layer rules can return
        # a precise 403; list/retrieve remain restricted to the active step only.
        if self.action in {"approve", "reject", "refer", "procurement", "select_pre_reviewers", "reviewer_candidates"}:
            visible |= Q(approvals__approver=user, approvals__cycle=F("cycle"))
        if self.action == "sign_pre_review":
            visible |= Q(pre_reviews__reviewer=user, pre_reviews__cycle=F("cycle"))
        if self.action == "answer_referral":
            visible |= Q(approvals__referrals__expert=user)
        return qs.filter(visible).distinct().order_by("-created_at")

    def _respond(self, req):
        req.refresh_from_db()
        return Response(self.get_serializer(req).data)

    def retrieve(self, request, *args, **kwargs):
        req = self.get_object()
        services.mark_first_view(req, request.user)
        return Response(self.get_serializer(req).data)

    def perform_create(self, serializer):
        data = serializer.validated_data
        serializer.instance = services.create_request(
            requester=self.request.user,
            unit=data["unit"],
            subject=data["subject"],
            description=data.get("description", ""),
            items=data.get("items", []),
        )

    def perform_update(self, serializer):
        ensure_owner_or_gm(self.request.user, serializer.instance)
        data = serializer.validated_data
        serializer.instance = services.update_request(
            serializer.instance,
            subject=data.get("subject"),
            description=data.get("description"),
            unit=data.get("unit"),
            items=data.get("items"),
        )

    def perform_destroy(self, instance):
        ensure_owner_or_gm(self.request.user, instance)
        services.delete_request(instance)
        from accounts.audit import log_action
        log_action(self.request.user, "request_delete", f"{instance.number or instance.pk} / {instance.subject}", self.request)

    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        req = self.get_object()
        ensure_owner_or_gm(request.user, req)
        services.submit_request(req)
        from accounts.audit import log_action
        log_action(request.user, "request_submit", f"{req.number or req.pk} / {req.subject}", request)
        return self._respond(req)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        req = self.get_object()
        ser = ApproveInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        services.approve_step(req, request.user, ser.validated_data["comment"])
        from accounts.audit import log_action
        log_action(request.user, "request_approve", f"{req.number or req.pk} / {req.subject}", request)
        return self._respond(req)

    @action(detail=True, methods=["get"], url_path="reviewer-candidates")
    def reviewer_candidates(self, request, pk=None):
        req = self.get_object()
        services._ensure_current_approver(req, request.user)
        if not req.approvals.filter(cycle=req.cycle, order=1, approver=request.user).exists():
            raise PermissionDenied("فقط تأییدکنندهٔ اول می‌تواند بررسی‌کننده انتخاب کند.")
        q = (request.query_params.get("q") or "").strip()
        users = User.objects.filter(hospital=req.hospital, is_active=True, approval_status="approved").order_by("last_name", "first_name")
        if q:
            users = users.filter(Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(national_code__icontains=q))
        chain = {x.approver_id: x.order for x in req.approvals.filter(cycle=req.cycle, order__gt=0)}
        already = set(req.pre_reviews.filter(cycle=req.cycle).values_list("reviewer_id", flat=True))
        return Response([{"id": u.pk, "name": f"{u.first_name} {u.last_name}", "in_chain_step": chain.get(u.pk), "already_selected": u.pk in already, "has_signature": u.has_valid_signature(), "is_normal_user": u.approved_role == "normal_user"} for u in users[:100]])

    @action(detail=True, methods=["post"], url_path="select-pre-reviewers")
    def select_pre_reviewers(self, request, pk=None):
        req = self.get_object()
        ser = PreReviewSelectionSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        services.select_pre_reviewers(req, request.user, ser.validated_data["reviewers"])
        return self._respond(req)

    @action(detail=True, methods=["post"], url_path="sign-pre-review")
    def sign_pre_review(self, request, pk=None):
        req = self.get_object()
        services.sign_pre_review(req, request.user)
        return self._respond(req)
    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        req = self.get_object()
        ser = RejectInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        services.reject_step(req, request.user, ser.validated_data["reason"])
        from accounts.audit import log_action
        log_action(request.user, "request_reject", f"{req.number or req.pk} / {req.subject}", request)
        return self._respond(req)

    @action(detail=True, methods=["post"])
    def refer(self, request, pk=None):
        req = self.get_object()
        ser = ReferInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        services.refer_step(req, request.user, ser.validated_data["expert"], ser.validated_data["note"])
        return self._respond(req)

    @action(detail=True, methods=["post"], url_path="answer-referral")
    def answer_referral(self, request, pk=None):
        req = self.get_object()
        ser = AnswerReferralInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        referral = get_object_or_404(
            ExpertReferral, pk=ser.validated_data["referral"], approval__request=req
        )
        services.answer_referral(referral, request.user, ser.validated_data["opinion"])
        return self._respond(req)


    @action(detail=True, methods=["get"], url_path="print")
    def print_copy(self, request, pk=None):
        req = self.get_object()
        if req.status == "draft":
            raise ValidationError({"detail": "این درخواست هنوز ثبت نشده است."})
        copy = request.query_params.get("copy", "store")
        if copy not in ("store", "accounting"):
            raise ValidationError({"copy": "نوع نسخه نامعتبر است."})
        return HttpResponse(printing.render_request_html(req, copy), content_type="text/html; charset=utf-8")

    @action(detail=True, methods=["get"], url_path="sheet")
    def sheet(self, request, pk=None):
        # فقط کسانی که اجازهٔ دیدن درخواست را دارند (get_object) برگه را می‌گیرند
        req = self.get_object()
        return Response(printing.sheet_data(req))

    @action(detail=True, methods=["post"])
    def procurement(self, request, pk=None):
        req = self.get_object()
        ser = ProcurementInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        services.add_procurement_entry(
            req, request.user, d["kind"], d["text"], d["percent"], d.get("status", "")
        )
        return self._respond(req)

class ApprovalChainView(APIView):
    permission_classes = [IsApprovedActiveUser, IsLocalManagerOrGeneralManager]

    def _hospital(self, request, hospital_id):
        hospital = get_object_or_404(Hospital, pk=hospital_id)
        if not can_manage_hospital(request.user, hospital.pk):
            raise PermissionDenied("این بیمارستان در محدوده دسترسی شما نیست.")
        return hospital

    def get(self, request, hospital_id):
        hospital = self._hospital(request, hospital_id)
        steps = ApprovalChainStep.objects.filter(hospital=hospital).select_related("approver")
        return Response(ChainStepSerializer(steps, many=True).data)

    def put(self, request, hospital_id):
        hospital = self._hospital(request, hospital_id)
        ser = ChainInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        services.replace_chain(hospital, ser.validated_data["steps"])
        steps = ApprovalChainStep.objects.filter(hospital=hospital).select_related("approver")
        return Response(ChainStepSerializer(steps, many=True).data)


class ApprovalSignatureView(APIView):
    permission_classes = [IsApprovedActiveUser]

    def _can_view(self, user, req):
        current_order = (
            req.approvals.filter(cycle=req.cycle, status=PurchaseApproval.Status.PENDING)
            .order_by("order").values_list("order", flat=True).first()
        )
        approver_qs = req.approvals.filter(cycle=req.cycle, approver=user)
        approver_can_view = (
            approver_qs.exists() if req.status == PurchaseRequest.Status.APPROVED
            else current_order is not None and approver_qs.filter(order__lte=current_order).exists()
        )
        current_review_order = (
            req.pre_reviews.filter(cycle=req.cycle, status=PreApprovalReview.Status.PENDING)
            .order_by("order").values_list("order", flat=True).first()
        )
        reviewer_qs = req.pre_reviews.filter(cycle=req.cycle, reviewer=user)
        reviewer_can_view = (
            reviewer_qs.exists() if current_review_order is None
            else reviewer_qs.filter(order__lte=current_review_order).exists()
        )
        return (
            is_general_manager(user)
            or req.requester_id == user.id
            or req.hospital_id in managed_hospital_ids(user)
            or approver_can_view
            or reviewer_can_view
            or req.approvals.filter(cycle=req.cycle, referrals__expert=user).exists()
            or (
                req.status == PurchaseRequest.Status.APPROVED
                and HospitalRole.objects.filter(
                    user=user, hospital_id=req.hospital_id,
                    role=HospitalRole.Role.PROCUREMENT_AGENT, is_active=True,
                ).exists()
            )
        )

    def get(self, request, pk):
        appr = get_object_or_404(PurchaseApproval.objects.select_related("request"), pk=pk)
        if not appr.signature or not self._can_view(request.user, appr.request):
            raise Http404
        name = appr.signature.name.lower()
        content_type = "image/jpeg" if name.endswith((".jpg", ".jpeg")) else "image/png"
        try:
            response = FileResponse(appr.signature.open("rb"), content_type=content_type)
            response["Cache-Control"] = "no-store"
            response["X-Content-Type-Options"] = "nosniff"
            return response
        except OSError:
            # مسیر در دیتابیس ثبت شده ولی فایل روی دیسک نیست؛ ۵۰۰ ایجاد نمی‌شود.
            raise Http404


class PreReviewSignatureView(APIView):
    permission_classes = [IsApprovedActiveUser]

    def get(self, request, pk):
        review = get_object_or_404(PreApprovalReview.objects.select_related("request"), pk=pk)
        req = review.request
        if not review.signature:
            raise Http404
        current_order = req.approvals.filter(
            cycle=req.cycle, status=PurchaseApproval.Status.PENDING
        ).order_by("order").values_list("order", flat=True).first()
        approver_qs = req.approvals.filter(cycle=req.cycle, approver=request.user)
        approver_can_view = (
            approver_qs.exists() if req.status == PurchaseRequest.Status.APPROVED
            else current_order is not None and approver_qs.filter(order__lte=current_order).exists()
        )
        current_review_order = req.pre_reviews.filter(
            cycle=req.cycle, status=PreApprovalReview.Status.PENDING
        ).order_by("order").values_list("order", flat=True).first()
        reviewer_qs = req.pre_reviews.filter(cycle=req.cycle, reviewer=request.user)
        reviewer_can_view = (
            reviewer_qs.exists() if current_review_order is None
            else reviewer_qs.filter(order__lte=current_review_order).exists()
        )
        allowed = (
            is_general_manager(request.user) or req.requester_id == request.user.id
            or req.hospital_id in managed_hospital_ids(request.user)
            or approver_can_view or reviewer_can_view
            or req.approvals.filter(cycle=req.cycle, referrals__expert=request.user).exists()
            or (req.status == PurchaseRequest.Status.APPROVED
                and HospitalRole.objects.filter(
                    user=request.user, hospital_id=req.hospital_id,
                    role=HospitalRole.Role.PROCUREMENT_AGENT, is_active=True,
                ).exists())
        )
        if not allowed:
            raise Http404
        name = review.signature.name.lower()
        content_type = "image/jpeg" if name.endswith((".jpg", ".jpeg")) else "image/png"
        try:
            response = FileResponse(review.signature.open("rb"), content_type=content_type)
            response["Cache-Control"] = "no-store"
            response["X-Content-Type-Options"] = "nosniff"
            return response
        except OSError:
            raise Http404


_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_JPEG_MAGIC = b"\xff\xd8\xff"
_MAX_LOGO_BYTES = 300 * 1024


def _ensure_print_template_access(user, hospital):
    if is_general_manager(user) or can_manage_hospital(user, hospital.pk):
        return
    if HospitalRole.objects.filter(
        user=user,
        hospital=hospital,
        role=HospitalRole.Role.PROCUREMENT_AGENT,
        is_active=True,
    ).exists():
        return
    raise PermissionDenied("فقط کارپرداز همان بیمارستان، مدیر محلی یا مدیر کل به قالب چاپ دسترسی دارد.")


def _template_for(request, hospital_id, *, for_edit=False):
    hospital = get_object_or_404(Hospital, pk=hospital_id, is_active=True)
    _ensure_print_template_access(request.user, hospital)
    if for_edit and not is_general_manager(request.user):
        raise PermissionDenied("فقط مدیر کل می‌تواند قالب چاپ بیمارستان را ویرایش کند.")
    tpl, _ = PrintTemplate.objects.get_or_create(hospital=hospital)
    return tpl


class PrintTemplateView(APIView):
    permission_classes = [IsApprovedActiveUser]

    def get(self, request, hospital_id):
        return Response(PrintTemplateSerializer(_template_for(request, hospital_id)).data)

    def put(self, request, hospital_id):
        tpl = _template_for(request, hospital_id, for_edit=True)
        ser = PrintTemplateSerializer(tpl, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save()
        return Response(ser.data)


class PrintLogoView(APIView):
    permission_classes = [IsApprovedActiveUser]
    parser_classes = [MultiPartParser]

    def post(self, request, hospital_id):
        tpl = _template_for(request, hospital_id, for_edit=True)
        f = request.FILES.get("logo")
        if f is None:
            raise ValidationError({"logo": "فایل لوگو را انتخاب کنید."})
        if f.size > _MAX_LOGO_BYTES:
            raise ValidationError({"logo": "حجم لوگو نباید بیشتر از ۳۰۰ کیلوبایت باشد."})
        data = f.read()
        if data.startswith(_PNG_MAGIC):
            ext = ".png"
        elif data.startswith(_JPEG_MAGIC):
            ext = ".jpg"
        else:
            raise ValidationError({"logo": "فقط فایل PNG یا JPG مجاز است."})
        old_logo_name = tpl.logo.name
        logo_storage = tpl.logo.storage
        stamp = dj_timezone.now().strftime("%Y%m%d%H%M%S")
        tpl.logo.save(f"{tpl.hospital_id}-{stamp}{ext}", ContentFile(data), save=True)
        if old_logo_name and old_logo_name != tpl.logo.name:
            try:
                logo_storage.delete(old_logo_name)
            except OSError:
                pass
        return Response({"detail": "لوگو ثبت شد.", "has_logo": True})



def _report_params(request):
    hospital = request.query_params.get("hospital")
    hospital_id = int(hospital) if hospital and hospital.isdigit() else None
    if hospital and hospital_id is None:
        raise ValidationError({"hospital": "شناسه بیمارستان نامعتبر است."})
    date_from = request.query_params.get("from")
    date_to = request.query_params.get("to")
    return (
        hospital_id,
        reports.parse_jalali_date(date_from, "from") if date_from else None,
        reports.parse_jalali_date(date_to, "to") if date_to else None,
    )


class IsReportViewer(BasePermission):
    message = "فقط مدیر محلی، مدیر کل یا کارپرداز بیمارستان به گزارش‌ها دسترسی دارد."

    def has_permission(self, request, view):
        user = request.user
        return (
            is_general_manager(user)
            or bool(managed_hospital_ids(user))
            or HospitalRole.objects.filter(
                user=user,
                role=HospitalRole.Role.PROCUREMENT_AGENT,
                is_active=True,
            ).exists()
        )


class ReportSummaryView(APIView):
    permission_classes = [IsApprovedActiveUser, IsReportViewer]

    def get(self, request):
        hospital_id, date_from, date_to = _report_params(request)
        qs = reports.build_queryset(request.user, hospital_id, date_from, date_to)
        return Response(reports.summary(qs))


class ReportExportView(APIView):
    permission_classes = [IsApprovedActiveUser, IsReportViewer]

    def get(self, request):
        hospital_id, date_from, date_to = _report_params(request)
        qs = reports.build_queryset(request.user, hospital_id, date_from, date_to)
        content = reports.build_excel(qs)
        response = HttpResponse(
            content,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = 'attachment; filename="purchase-requests.xlsx"'
        return response



class MyUnitsView(APIView):
    permission_classes = [IsApprovedActiveUser]

    def get(self, request):
        memberships = UnitMembership.objects.filter(user=request.user, is_active=True).select_related("unit__hospital")
        return Response([
            {"id": m.unit.id, "name": m.unit.name, "hospital_name": m.unit.hospital.name}
            for m in memberships if m.unit.is_active
        ])



class MyExpertsView(APIView):
    """کارشناسان زیرمجموعهٔ واحدهای من؛ فقط همان‌ها برای ارجاع تخصصی قابل انتخاب‌اند."""

    permission_classes = [IsApprovedActiveUser]

    def get(self, request):
        my_units = list(UnitMembership.objects.filter(user=request.user, is_active=True).values_list("unit_id", flat=True))
        targets = services._descendant_unit_ids(my_units)
        members = (
            UnitMembership.objects.filter(
                unit_id__in=targets, is_active=True, user__approval_status="approved", user__is_active=True,
            )
            .exclude(user=request.user)
            .select_related("user", "unit")
            .order_by("user__last_name", "user__first_name")
        )
        seen = {}
        for m in members:
            seen.setdefault(m.user_id, {
                "id": m.user_id,
                "name": f"{m.user.first_name} {m.user.last_name}",
                "unit": m.unit.name,
            })
        return Response(list(seen.values()))


# ---------- ضمائم درخواست (عکس، PDF، اکسل، ورد) ----------
MAX_ATTACHMENTS_PER_REQUEST = 10
MAX_ATTACHMENT_BYTES = 20 * 1024 * 1024
ATTACHMENT_SIGNATURES = {
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".pdf": (b"%PDF-",),
    # xlsx و docx هر دو بر پایهٔ zip هستند؛ xls و doc قدیمی بر پایهٔ OLE
    ".xlsx": (b"PK\x03\x04",),
    ".docx": (b"PK\x03\x04",),
    ".xls": (b"\xd0\xcf\x11\xe0",),
    ".doc": (b"\xd0\xcf\x11\xe0",),
}


class RequestAttachmentListView(APIView):
    permission_classes = [IsApprovedActiveUser]
    parser_classes = [MultiPartParser]

    def get(self, request, pk):
        req = get_object_or_404(PurchaseRequest, pk=pk)
        if not can_access_attachments(request.user, req):
            raise PermissionDenied("دسترسی به ضمائم این درخواست را ندارید.")
        qs = req.attachments.select_related("uploaded_by")
        return Response(PurchaseAttachmentSerializer(qs, many=True).data)

    def post(self, request, pk):
        req = get_object_or_404(PurchaseRequest, pk=pk)
        if not can_access_attachments(request.user, req):
            raise PermissionDenied("دسترسی به ضمائم این درخواست را ندارید.")
        if req.attachments.count() >= MAX_ATTACHMENTS_PER_REQUEST:
            raise ValidationError({"detail": f"حداکثر {MAX_ATTACHMENTS_PER_REQUEST} فایل برای هر درخواست مجاز است."})
        f = request.FILES.get("file")
        if f is None:
            raise ValidationError({"detail": "فایل را انتخاب کنید."})
        if f.size > MAX_ATTACHMENT_BYTES:
            raise ValidationError({"detail": "حجم فایل نباید بیشتر از ۲۰ مگابایت باشد."})
        ext = "." + f.name.rsplit(".", 1)[-1].lower() if "." in f.name else ""
        sigs = ATTACHMENT_SIGNATURES.get(ext)
        if not sigs:
            raise ValidationError({"detail": "فقط عکس (PNG/JPG)، PDF، اکسل یا ورد مجاز است."})
        head = f.read(8)
        f.seek(0)
        if not any(head.startswith(sig) for sig in sigs):
            raise ValidationError({"detail": "محتوای فایل با پسوند آن همخوانی ندارد."})
        att = PurchaseAttachment.objects.create(
            request=req, file=f, original_name=f.name[:255],
            content_type=f.content_type or "", size=f.size, uploaded_by=request.user,
        )
        from accounts.audit import log_action
        log_action(request.user, "attachment_upload", f"درخواست {req.number or req.pk} / {att.original_name}", request)
        return Response(PurchaseAttachmentSerializer(att).data, status=201)


class RequestAttachmentDetailView(APIView):
    permission_classes = [IsApprovedActiveUser]

    def get(self, request, pk):
        att = get_object_or_404(PurchaseAttachment, pk=pk)
        if not can_access_attachments(request.user, att.request):
            raise PermissionDenied("دسترسی به این فایل را ندارید.")
        from accounts.audit import log_action
        log_action(request.user, "attachment_download",
                   f"درخواست {att.request.number or att.request_id} / {att.original_name}", request)
        try:
            file_handle = att.file.open("rb")
        except OSError:
            raise Http404
        resp = FileResponse(file_handle, content_type=att.content_type or "application/octet-stream",
                             as_attachment=True, filename=att.original_name)
        resp["Cache-Control"] = "no-store"
        resp["X-Content-Type-Options"] = "nosniff"
        return resp

    def delete(self, request, pk):
        att = get_object_or_404(PurchaseAttachment, pk=pk)
        if not (att.uploaded_by_id == request.user.id or is_general_manager(request.user)):
            raise PermissionDenied("فقط بارگذارندهٔ فایل یا مدیر کل می‌تواند آن را حذف کند.")
        req, name = att.request, att.original_name
        att.delete()
        from accounts.audit import log_action
        log_action(request.user, "attachment_delete", f"درخواست {req.number or req.pk} / {name}", request)
        return Response(status=204)
