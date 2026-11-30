import io
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.db.models import Count
from rest_framework.exceptions import PermissionDenied, ValidationError

from organization.models import Hospital
from organization.scope import is_general_manager, managed_hospital_ids

from .jalali import gregorian_to_jalali, jalali_to_gregorian
from .models import PurchaseRequest

TEHRAN = ZoneInfo("Asia/Tehran")
def _excel_safe_text(value):
    """Prevent spreadsheet formula injection from user-controlled text."""
    if not isinstance(value, str):
        return value
    if value.lstrip("\ufeff\u200b\t\r\n ").startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


PROCUREMENT_LABELS = {
    "": "شروع نشده",
    "under_review": "درخواست در حال بررسی است",
    "in_progress": "درخواست در حال خریداری است",
    "no_budget": "درخواست بودجه کافی ندارد",
    "purchased": "درخواست خریداری شد",
    "supplied": "تأمین شده",
    "delivered_partial": "تحویل جزئی",
    "delivered_full": "درخواست خریداری و به انبار تحویل شده است",
}


def jdate(dt):
    if not dt:
        return ""
    local = dt.astimezone(TEHRAN)
    jy, jm, jd = gregorian_to_jalali(local.year, local.month, local.day)
    return f"{jy}/{jm:02d}/{jd:02d}"


def parse_jalali_date(text, field):
    try:
        jy, jm, jd = (int(x) for x in text.split("/"))
        gy, gm, gd = jalali_to_gregorian(jy, jm, jd)
        return datetime(gy, gm, gd, tzinfo=TEHRAN).date()
    except (ValueError, AttributeError):
        raise ValidationError({field: "تاریخ باید به شکل ۱۴۰۵/۰۸/۲۴ باشد."})


def build_queryset(user, hospital_id=None, date_from=None, date_to=None):
    if date_from and date_to and date_from > date_to:
        raise ValidationError({"to": "تاریخ پایان نباید قبل از تاریخ شروع باشد."})
    if is_general_manager(user):
        ids = [hospital_id] if hospital_id else None
    else:
        from organization.models import HospitalRole

        managed = set(managed_hospital_ids(user))
        purchaser_hospitals = set(HospitalRole.objects.filter(
            user=user,
            role=HospitalRole.Role.PROCUREMENT_AGENT,
            is_active=True,
        ).values_list("hospital_id", flat=True))
        permitted_hospitals = managed | purchaser_hospitals
        if hospital_id and hospital_id not in permitted_hospitals:
            raise PermissionDenied("این بیمارستان در محدوده دسترسی شما نیست.")
        ids = [hospital_id] if hospital_id else sorted(permitted_hospitals)
    qs = PurchaseRequest.objects.exclude(status="draft").select_related("hospital", "unit", "requester")
    if ids is not None:
        qs = qs.filter(hospital_id__in=ids)
    if date_from:
        qs = qs.filter(submitted_at__gte=datetime.combine(date_from, datetime.min.time(), tzinfo=TEHRAN))
    if date_to:
        end = datetime.combine(date_to + timedelta(days=1), datetime.min.time(), tzinfo=TEHRAN)
        qs = qs.filter(submitted_at__lt=end)
    return qs


def summary(qs):
    by_status = {
        PurchaseRequest.Status(row["status"]).label: row["n"]
        for row in qs.values("status").annotate(n=Count("id")).order_by()
    }
    by_procurement = {
        PROCUREMENT_LABELS.get(row["procurement_status"], "نامشخص"): row["n"]
        for row in qs.values("procurement_status").annotate(n=Count("id")).order_by()
    }
    by_hospital = [
        {"hospital": row["hospital__name"], "count": row["n"]}
        for row in qs.values("hospital__name").annotate(n=Count("id")).order_by("hospital__name")
    ]
    return {"total": qs.count(), "by_status": by_status, "by_procurement": by_procurement, "by_hospital": by_hospital}


def build_excel(qs):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font

    wb = Workbook()
    ws = wb.active
    ws.title = "درخواست‌ها"
    ws.sheet_view.rightToLeft = True
    headers = [
        "شماره درخواست", "تاریخ ثبت", "بیمارستان", "واحد", "ثبت‌کننده", "موضوع",
        "وضعیت", "وضعیت کارپردازی", "درصد پیشرفت", "تاریخ تکمیل",
    ]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.alignment = Alignment(horizontal="center")
    for req in qs.order_by("submitted_at", "id"):
        ws.append([
            _excel_safe_text(value) for value in [
                req.number,
                jdate(req.submitted_at),
                req.hospital.name,
                req.unit.name,
                f"{req.requester.first_name} {req.requester.last_name}",
                req.subject,
                req.get_status_display(),
                PROCUREMENT_LABELS.get(req.procurement_status, "نامشخص"),
                req.progress_percent,
                jdate(req.completed_at),
            ]
        ])
    for column in ws.columns:
        width = max(len(str(c.value or "")) for c in column) + 4
        ws.column_dimensions[column[0].column_letter].width = min(width, 45)
    ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
