import base64
import os
from html import escape
from zoneinfo import ZoneInfo

from .jalali import gregorian_to_jalali
from .models import PreApprovalReview, PrintTemplate

TEHRAN = ZoneInfo("Asia/Tehran")
_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}


def _file_data_uri(field_file):
    if not field_file:
        return ""
    ext = os.path.splitext(field_file.name)[1].lower()
    try:
        field_file.open("rb")
        data = field_file.read()
        field_file.close()
    except OSError:
        # مسیر در دیتابیس ثبت شده ولی فایل روی دیسک نیست؛ برای چاپ خالی برگردانده می‌شود
        # تا سیستم دچار خطای ۵۰۰ نشود.
        return ""
    return f"data:{_MIME.get(ext, 'image/png')};base64,{base64.b64encode(data).decode()}"


def _jdate(dt):
    if not dt:
        return ""
    local = dt.astimezone(TEHRAN)
    jy, jm, jd = gregorian_to_jalali(local.year, local.month, local.day)
    return f"{jy}/{jm:02d}/{jd:02d}"


def _multiline(text):
    return escape(text or "").replace("\n", "<br>")


def template_snapshot(hospital):
    """قالب در لحظهٔ ثبت درخواست ثابت می‌شود؛ تغییرات بعدی روی درخواست‌های قبلی اثری ندارد."""
    tpl, _ = PrintTemplate.objects.get_or_create(hospital=hospital)
    return {
        "hospital_name": tpl.hospital_name or hospital.name,
        "header_text": tpl.header_text,
        "footer_text": tpl.footer_text,
        "store_title": tpl.store_title,
        "accounting_title": tpl.accounting_title,
        "logo": _file_data_uri(tpl.logo),
    }


def render_request_html(req, copy):
    snap = req.print_snapshot or {}
    if copy == "accounting":
        title = snap.get("accounting_title") or "نسخه حسابداری"
    else:
        title = snap.get("store_title") or "نسخه انبار"

    rows = "".join(
        f"<tr><td>{i}</td><td>{escape(it.name)}</td><td>{it.quantity}</td>"
        f"<td>{escape(it.unit_of_measure)}</td><td>{escape(it.description)}</td></tr>"
        for i, it in enumerate(req.items.all(), start=1)
    )
    signer_rows = []
    for a in req.approvals.filter(cycle=req.cycle).select_related("approver"):
        signer_rows.append({
            "signed_at": a.signed_at, "phase": 2, "order": a.order,
            "label": "ثبت‌کننده" if a.order == 0 else (a.label or f"مرحلهٔ {a.order}"),
            "name": f"{a.approver.first_name} {a.approver.last_name}",
            "signature": a.signature, "status": a.status,
        })
    for r in req.pre_reviews.filter(cycle=req.cycle).select_related("reviewer"):
        signer_rows.append({
            "signed_at": r.signed_at, "phase": 1, "order": r.order,
            "label": f"بررسی اولیه {r.order}",
            "name": f"{r.reviewer.first_name} {r.reviewer.last_name}",
            "signature": r.signature, "status": r.status,
        })
    signer_rows.sort(key=lambda x: (0, x["signed_at"].isoformat()) if x["signed_at"] else (1, x["phase"], x["order"]))
    sigs = "".join(
        '<div class="sig">'
        f'<div class="role">{escape(row["label"])}</div>'
        + (f'<img src="{_file_data_uri(row["signature"])}">' if row["signature"] else '<div class="unsigned">در انتظار امضا</div>')
        + f'<div class="name">{escape(row["name"])}</div>'
        + "</div>"
        for row in signer_rows
    )
    logo = snap.get("logo", "")
    logo_img = f'<img class="logo" src="{logo}">' if logo else ""
    requester = f"{req.requester.first_name} {req.requester.last_name}"

    return f"""<!doctype html>
<html lang="fa" dir="rtl"><head><meta charset="utf-8"><title>{escape(title)}</title>
<style>
@page{{size:A4;margin:8mm}}
*{{box-sizing:border-box}}
body{{font-family:Vazirmatn,Tahoma,'Segoe UI',sans-serif;margin:0;padding:16px;color:#12202B;font-size:13px;line-height:1.9;text-align:center;background:#fff}}
.page{{border:3px solid #0B7A6E;border-radius:14px;padding:6px;min-height:270mm}}
.inner{{border:1px solid #0B7A6E;border-radius:10px;padding:22px 26px;min-height:calc(270mm - 14px)}}
.head{{display:flex;flex-direction:column;align-items:center;gap:4px;border-bottom:2px solid #0B7A6E;padding-bottom:14px}}
.logo{{max-height:72px;max-width:180px}}
.hosp{{font-size:20px;font-weight:700;color:#085A51}}
.htxt{{color:#55657A;font-size:12px}}
.title{{display:inline-block;margin:18px 0 10px;padding:4px 26px;border:1.5px solid #0B7A6E;border-radius:999px;background:#E6F2F0;color:#085A51;font-size:16px;font-weight:700}}
.meta{{display:flex;flex-wrap:wrap;justify-content:center;gap:8px;margin-top:6px}}
.meta span{{border:1px solid #D5DCE5;background:#F7F9FB;border-radius:8px;padding:2px 12px}}
.subject{{margin-top:10px;font-weight:700;font-size:14px}}
.desc{{margin-top:2px;color:#33414F}}
table{{width:100%;border-collapse:collapse;margin-top:16px;border:1.5px solid #0B7A6E}}
th{{background:#E6F2F0;color:#085A51}}
td,th{{border:1px solid #9AA7B5;padding:6px 8px;text-align:center;vertical-align:middle}}
.sigtitle{{margin-top:26px;font-weight:700;color:#085A51}}
.sigs{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin-top:10px}}
.sig{{border:1px solid #9AA7B5;border-radius:10px;padding:8px;text-align:center;min-height:110px;display:flex;flex-direction:column;align-items:center;justify-content:space-between;page-break-inside:avoid;break-inside:avoid}}
.sig .role{{font-size:12px;color:#55657A}}
.sig img{{max-width:100%;max-height:60px}}
.sig .name{{font-weight:700}} .unsigned{{font-size:11px;color:#8A94A3}}
.foot{{margin-top:26px;border-top:1px solid #C9D2DC;padding-top:8px;font-size:12px;color:#55657A}}
@media print{{body{{padding:0}} .page{{min-height:0}} .inner{{min-height:0}}}}
</style></head><body>
<div class="page"><div class="inner">
<div class="head">{logo_img}<div class="hosp">{escape(snap.get("hospital_name", ""))}</div>
<div class="htxt">{_multiline(snap.get("header_text", ""))}</div></div>
<div class="title">{escape(title)}</div>
<div class="meta"><span>شماره: {escape(req.number)}</span><span>تاریخ ثبت: {_jdate(req.submitted_at)}</span><span>واحد: {escape(req.unit.name)}</span><span>ثبت‌کننده: {escape(requester)}</span></div>
<div class="subject">موضوع: {escape(req.subject)}</div>
<div class="desc">{_multiline(req.description)}</div>
<table><tr><th>ردیف</th><th>شرح قلم</th><th>تعداد</th><th>واحد</th><th>توضیحات</th></tr>{rows}</table>
<div class="sigtitle">امضاها</div>
<div class="sigs">{sigs}</div>
<div class="foot">{_multiline(snap.get("footer_text", ""))}</div>
</div></div>
</body></html>"""


def sheet_data(req):
    """دادهٔ برگهٔ درخواست برای ساخت تصویر برگه در مرورگر (برای پیش‌نویس هم کار می‌کند)."""
    snap = req.print_snapshot or template_snapshot(req.hospital)
    requester = f"{req.requester.first_name} {req.requester.last_name}"
    return {
        "title": "برگه درخواست خرید",
        "hospital_name": snap.get("hospital_name") or req.hospital.name,
        "header_text": snap.get("header_text", ""),
        "footer_text": snap.get("footer_text", ""),
        "logo": snap.get("logo", ""),
        "number": req.number,
        "date": _jdate(req.submitted_at or req.created_at),
        "unit": req.unit.name,
        "requester": requester,
        "subject": req.subject,
        "description": req.description,
        "items": [
            {
                "name": it.name,
                "quantity": f"{it.quantity.normalize():f}",
                "unit_of_measure": it.unit_of_measure,
                "description": it.description,
            }
            for it in req.items.all()
        ],
    }
