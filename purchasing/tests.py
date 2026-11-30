import re

from django.core.files.base import ContentFile
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import User
from notifications.models import Notification
from organization.models import Hospital, HospitalRole, OrgUnit
from organization.services import add_membership

from .jalali import gregorian_to_jalali
from .models import ApprovalChainStep, PurchaseApproval, PurchaseRequest

PASSWORD = "Strong-pass-123"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32
NUMBER_RE = re.compile(r"^\d{4}\d{2}-\d{4}$")


class JalaliTests(TestCase):
    def test_known_dates(self):
        self.assertEqual(gregorian_to_jalali(2026, 11, 15), (1405, 8, 24))
        self.assertEqual(gregorian_to_jalali(2026, 3, 21), (1405, 1, 1))


class PurchaseTests(TestCase):
    def setUp(self):
        self.h = Hospital.objects.create(name="بیمارستان یک", code="H1")
        self.unit = OrgUnit.objects.create(hospital=self.h, name="واحد یک", code="U1")
        self.other_unit = OrgUnit.objects.create(hospital=self.h, name="واحد دو", code="U2")
        self.user = User.objects.create_user(
            national_code="4000000001", password=PASSWORD, first_name="ن", last_name="ن",
            hospital=self.h, approval_status="approved",
        )
        add_membership(user=self.user, unit=self.unit, is_primary=True)
        self.user.signature.save("sig.png", ContentFile(PNG), save=True)
        self.lm = User.objects.create_user(
            national_code="4000000002", password=PASSWORD, first_name="م", last_name="ل",
            approval_status="approved",
        )
        HospitalRole.objects.create(user=self.lm, hospital=self.h)
        self.approvers = []
        for i in range(3):
            u = User.objects.create_user(
                national_code=f"500000000{i}", password=PASSWORD, first_name="ت", last_name=str(i),
                hospital=self.h, approval_status="approved",
            )
            self._sign(u)
            ApprovalChainStep.objects.create(hospital=self.h, order=i + 1, approver=u, label=f"مرحله {i + 1}")
            self.approvers.append(u)
        self.client = APIClient()
        self.client.force_login(self.user)

    def _sign(self, user):
        user.signature.save("sig.png", ContentFile(PNG), save=True)

    def _create(self, unit=None):
        return self.client.post("/api/purchasing/requests/", {
            "unit": (unit or self.unit).pk,
            "subject": "کاغذ اداری",
            "description": "",
            "items": [{"name": "کاغذ A4", "quantity": "10", "unit_of_measure": "بسته"}],
        }, format="json")

    def _submit(self, pk):
        return self.client.post(f"/api/purchasing/requests/{pk}/submit/")

    def _ready(self):
        pk = self._create().data["id"]
        self.assertEqual(self._submit(pk).status_code, 200)
        return pk

    def _act(self, approver, pk, action, body=None):
        self.client.force_login(approver)
        return self.client.post(f"/api/purchasing/requests/{pk}/{action}/", body or {}, format="json")

    def test_sheet_data_for_draft_and_access(self):
        pk = self._create().data["id"]
        r = self.client.get(f"/api/purchasing/requests/{pk}/sheet/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["items"][0]["name"], "کاغذ A4")
        outsider = User.objects.create_user(
            national_code="4000000099", password=PASSWORD, first_name="x", last_name="y",
            hospital=self.h, approval_status="approved",
        )
        self.client.force_login(outsider)
        self.assertEqual(self.client.get(f"/api/purchasing/requests/{pk}/sheet/").status_code, 404)

    def test_submit_rejects_fewer_than_three_steps(self):
        ApprovalChainStep.objects.filter(hospital=self.h, order=3).delete()
        pk = self._create().data["id"]
        self.assertEqual(self._submit(pk).status_code, 400)

    def test_submit_accepts_ten_approval_steps(self):
        for i in range(7):
            u = User.objects.create_user(
                national_code=f"51000000{i:02d}", password=PASSWORD, first_name="ت", last_name=str(i),
                hospital=self.h, approval_status="approved",
            )
            self._sign(u)
            ApprovalChainStep.objects.create(hospital=self.h, order=i + 4, approver=u)
        pk = self._create().data["id"]
        response = self._submit(pk)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(PurchaseApproval.objects.filter(request_id=pk, cycle=1).count(), 11)

    def test_submit_rejects_more_than_ten_steps(self):
        for i in range(8):
            u = User.objects.create_user(
                national_code=f"52000000{i:02d}", password=PASSWORD, first_name="ت", last_name=str(i),
                hospital=self.h, approval_status="approved",
            )
            self._sign(u)
            ApprovalChainStep.objects.create(hospital=self.h, order=i + 4, approver=u)
        pk = self._create().data["id"]
        self.assertEqual(self._submit(pk).status_code, 400)

    def test_submit_rejects_inactive_or_unsigned_approver(self):
        pk = self._create().data["id"]
        self.approvers[0].is_active = False
        self.approvers[0].save(update_fields=["is_active"])
        response = self._submit(pk)
        self.assertEqual(response.status_code, 400)
        self.assertIn("تأییدکنندگان", response.data["detail"])
    def test_approver_only_sees_request_at_their_current_step(self):
        pk = self._ready()
        first = APIClient()
        first.force_authenticate(self.approvers[0])
        self.assertEqual(first.get(f"/api/purchasing/requests/{pk}/").status_code, 200)
        second = APIClient()
        second.force_authenticate(self.approvers[1])
        self.assertEqual(second.get(f"/api/purchasing/requests/{pk}/").status_code, 404)
        self.assertEqual(self._act(self.approvers[0], pk, "approve").status_code, 200)
        self.assertEqual(first.get(f"/api/purchasing/requests/{pk}/").status_code, 200)
        self.assertEqual(second.get(f"/api/purchasing/requests/{pk}/").status_code, 200)
    def test_submit_assigns_number_and_locks_edit(self):
        res = self._create()
        self.assertEqual(res.status_code, 201, res.data)
        pk = res.data["id"]
        self.assertEqual(res.data["number"], "")
        res = self._submit(pk)
        self.assertEqual(res.status_code, 200)
        self.assertTrue(NUMBER_RE.match(res.data["number"]), res.data["number"])
        res = self.client.patch(f"/api/purchasing/requests/{pk}/", {"subject": "تغییر"}, format="json")
        self.assertEqual(res.status_code, 400)

    def test_numbers_increase_per_hospital(self):
        a = self._create().data["id"]
        b = self._create().data["id"]
        na = self._submit(a).data["number"]
        nb = self._submit(b).data["number"]
        self.assertNotEqual(na, nb)
        self.assertEqual(na[:6], nb[:6])
        self.assertTrue(nb.endswith("0002"))

    def test_unit_must_belong_to_requester(self):
        self.assertEqual(self._create(unit=self.other_unit).status_code, 400)

    def test_manager_sees_but_cannot_edit(self):
        pk = self._create().data["id"]
        self.client.force_login(self.lm)
        self.assertEqual(self.client.get("/api/purchasing/requests/").status_code, 200)
        res = self.client.patch(f"/api/purchasing/requests/{pk}/", {"subject": "x"}, format="json")
        self.assertEqual(res.status_code, 403)

    def test_delete_only_before_first_review(self):
        draft = self._create().data["id"]
        self.assertEqual(self.client.delete(f"/api/purchasing/requests/{draft}/").status_code, 204)
        sent = self._create().data["id"]
        self._submit(sent)
        self.assertEqual(self.client.delete(f"/api/purchasing/requests/{sent}/").status_code, 204)
        sent2 = self._create().data["id"]
        self._submit(sent2)
        PurchaseRequest.objects.filter(pk=sent2).update(first_viewed_at="2026-11-15T10:00:00Z")
        self.assertEqual(self.client.delete(f"/api/purchasing/requests/{sent2}/").status_code, 400)

    def test_full_approval_flow(self):
        pk = self._ready()
        for approver in self.approvers:
            res = self._act(approver, pk, "approve", {"comment": "ok"})
            self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(PurchaseRequest.objects.get(pk=pk).status, "approved")
        self.assertTrue(PurchaseApproval.objects.filter(request_id=pk, order=0, approver=self.user, status="approved").exists())
        self.assertEqual(PurchaseApproval.objects.filter(request_id=pk, status="approved").count(), 4)

    def test_inactive_expert_is_rejected_and_old_referral_expires_after_resubmit(self):
        from .models import ExpertReferral

        child = OrgUnit.objects.create(hospital=self.h, parent=self.unit, name="واحد تخصصی", code="EX1")
        approver = self.approvers[0]
        add_membership(user=approver, unit=self.unit, is_primary=True)
        expert = User.objects.create_user(
            national_code="5000000099", password=PASSWORD, first_name="ک", last_name="ت",
            hospital=self.h, approval_status="approved",
        )
        add_membership(user=expert, unit=child, is_primary=True)
        expert.is_active = False
        expert.save(update_fields=["is_active"])
        pk = self._ready()
        response = self._act(approver, pk, "refer", {"expert": expert.pk, "note": "بررسی"})
        self.assertEqual(response.status_code, 400)
        expert.is_active = True
        expert.save(update_fields=["is_active"])
        response = self._act(approver, pk, "refer", {"expert": expert.pk, "note": "بررسی"})
        self.assertEqual(response.status_code, 200, response.data)
        referral = ExpertReferral.objects.get(expert=expert)
        self.assertEqual(self._act(approver, pk, "reject", {"reason": "نیاز به اصلاح"}).status_code, 200)
        self.client.force_login(self.user)
        self.assertEqual(self._submit(pk).status_code, 200)
        self.client.force_login(expert)
        response = self.client.post(
            f"/api/purchasing/requests/{pk}/answer-referral/",
            {"referral": referral.pk, "opinion": "نظر کارشناسی"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
    def test_out_of_turn_approver_is_blocked(self):
        pk = self._ready()
        self.assertEqual(self._act(self.approvers[2], pk, "approve").status_code, 403)

    def test_reject_returns_then_resubmit_restarts_chain(self):
        pk = self._ready()
        self.assertEqual(self._act(self.approvers[0], pk, "approve").status_code, 200)
        self.assertEqual(self._act(self.approvers[1], pk, "reject", {"reason": "قیمت بالاست"}).status_code, 200)
        req = PurchaseRequest.objects.get(pk=pk)
        self.assertEqual(req.status, "returned")
        self.client.force_login(self.user)
        self.assertEqual(self._submit(pk).status_code, 200)
        req.refresh_from_db()
        self.assertEqual(req.cycle, 2)
        self.assertEqual(req.approvals.filter(cycle=2, status="pending").order_by("order").first().approver_id,
                         self.approvers[0].pk)
        self.assertEqual(PurchaseApproval.objects.filter(request_id=pk).count(), 8)



class PrintTests(TestCase):
    def setUp(self):
        self.h = Hospital.objects.create(name="بیمارستان الف", code="PH1")
        self.h2 = Hospital.objects.create(name="بیمارستان ب", code="PH2")
        self.unit = OrgUnit.objects.create(hospital=self.h, name="واحد", code="PU1")
        self.user = User.objects.create_user(
            national_code="6000000001", password=PASSWORD, first_name="ن", last_name="ن",
            hospital=self.h, approval_status="approved",
        )
        add_membership(user=self.user, unit=self.unit, is_primary=True)
        self.user.signature.save("sig.png", ContentFile(PNG), save=True)
        self.lm = User.objects.create_user(
            national_code="6000000002", password=PASSWORD, first_name="م", last_name="ل",
            approval_status="approved",
        )
        self.gm = User.objects.create_user(
            national_code="6000000004", password=PASSWORD, first_name="مدیر", last_name="کل",
            is_general_manager=True, approval_status="approved",
        )
        HospitalRole.objects.create(user=self.lm, hospital=self.h)
        self.buyer = User.objects.create_user(
            national_code="6000000003", password=PASSWORD, first_name="ک", last_name="پ",
            hospital=self.h, approval_status="approved", approved_role="normal_user",
        )
        HospitalRole.objects.create(
            user=self.buyer, hospital=self.h, role=HospitalRole.Role.PROCUREMENT_AGENT,
        )
        for i in range(3):
            u = User.objects.create_user(
                national_code=f"610000000{i}", password=PASSWORD, first_name="ت", last_name=str(i),
                hospital=self.h, approval_status="approved",
            )
            u.signature.save("sig.png", ContentFile(PNG), save=True)
            ApprovalChainStep.objects.create(hospital=self.h, order=i + 1, approver=u, label=f"مرحله {i + 1}")
        self.client = APIClient()

    def _submitted(self):
        self.client.force_login(self.user)
        res = self.client.post("/api/purchasing/requests/", {
            "unit": self.unit.pk, "subject": "کاغذ", "description": "",
            "items": [{"name": "کاغذ", "quantity": "2", "unit_of_measure": "بسته"}],
        }, format="json")
        pk = res.data["id"]
        self.assertEqual(self.client.post(f"/api/purchasing/requests/{pk}/submit/").status_code, 200)
        return pk

    def test_hospital_roles_can_edit_only_their_hospital_template(self):
        self.client.force_login(self.lm)
        self.assertEqual(self.client.put(
            f"/api/purchasing/print-templates/{self.h.pk}/", {"hospital_name": "قالب مدیر محلی"}, format="json"
        ).status_code, 200)
        self.client.force_login(self.buyer)
        self.assertEqual(self.client.put(
            f"/api/purchasing/print-templates/{self.h.pk}/", {"hospital_name": "قالب کارپرداز"}, format="json"
        ).status_code, 200)
        self.client.force_login(self.gm)
        self.assertEqual(self.client.put(
            f"/api/purchasing/print-templates/{self.h.pk}/",
            {"hospital_name": "بیمارستان نمونه", "store_title": "انبار"}, format="json"
        ).status_code, 200)
        self.assertEqual(self.client.put(
            f"/api/purchasing/print-templates/{self.h2.pk}/", {"hospital_name": "بیمارستان دوم"}, format="json"
        ).status_code, 200)

    def test_print_uses_template_at_request_creation_time(self):
        self.client.force_login(self.gm)
        self.client.put(f"/api/purchasing/print-templates/{self.h.pk}/",
                        {"hospital_name": "بیمارستان اول"}, format="json")
        pk = self._submitted()
        self.client.force_login(self.gm)
        self.client.put(f"/api/purchasing/print-templates/{self.h.pk}/",
                        {"hospital_name": "بیمارستان دوم", "accounting_title": "حسابداری جدید"}, format="json")
        self.client.force_login(self.lm)
        html = self.client.get(f"/api/purchasing/requests/{pk}/print/?copy=store").content.decode()
        self.assertIn("بیمارستان اول", html)
        self.assertNotIn("بیمارستان دوم", html)
        self.assertIn("نسخه انبار", html)
        acc = self.client.get(f"/api/purchasing/requests/{pk}/print/?copy=accounting").content.decode()
        self.assertIn("نسخه حسابداری", acc)
        self.assertNotIn("حسابداری جدید", acc)

    def test_logo_upload_appears_on_print(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.client.force_login(self.gm)
        logo = SimpleUploadedFile("logo.png", PNG, content_type="image/png")
        res = self.client.post(f"/api/purchasing/print-templates/{self.h.pk}/logo/", {"logo": logo}, format="multipart")
        self.assertEqual(res.status_code, 200, res.data)
        pk = self._submitted()
        self.client.force_login(self.lm)
        html = self.client.get(f"/api/purchasing/requests/{pk}/print/").content.decode()
        self.assertIn("data:image/png;base64,", html)



class ProcurementTests(TestCase):
    def setUp(self):
        self.h = Hospital.objects.create(name="بیمارستان کارپردازی", code="PR1")
        self.unit = OrgUnit.objects.create(hospital=self.h, name="واحد", code="PRU1")
        self.user = User.objects.create_user(
            national_code="7000000001", password=PASSWORD, first_name="ن", last_name="ن",
            hospital=self.h, approval_status="approved",
        )
        add_membership(user=self.user, unit=self.unit, is_primary=True)
        self.user.signature.save("sig.png", ContentFile(PNG), save=True)
        self.buyer = User.objects.create_user(
            national_code="7000000002", password=PASSWORD, first_name="خ", last_name="ر",
            hospital=self.h, approval_status="approved", approved_role="normal_user",
        )
        HospitalRole.objects.create(
            user=self.buyer, hospital=self.h, role=HospitalRole.Role.PROCUREMENT_AGENT,
        )
        self.approvers = []
        for i in range(3):
            u = User.objects.create_user(
                national_code=f"720000000{i}", password=PASSWORD, first_name="ت", last_name=str(i),
                hospital=self.h, approval_status="approved",
            )
            u.signature.save("sig.png", ContentFile(PNG), save=True)
            ApprovalChainStep.objects.create(hospital=self.h, order=i + 1, approver=u, label=f"مرحله {i + 1}")
            self.approvers.append(u)
        self.client = APIClient()

    def _approved_request(self):
        self.client.force_login(self.user)
        res = self.client.post("/api/purchasing/requests/", {
            "unit": self.unit.pk, "subject": "کاغذ", "description": "",
            "items": [{"name": "کاغذ", "quantity": "2", "unit_of_measure": "بسته"}],
        }, format="json")
        pk = res.data["id"]
        self.assertEqual(self.client.post(f"/api/purchasing/requests/{pk}/submit/").status_code, 200)
        for approver in self.approvers:
            self.client.force_login(approver)
            res = self.client.post(f"/api/purchasing/requests/{pk}/approve/", {"comment": "ok"}, format="json")
            self.assertEqual(res.status_code, 200, res.data)
        return pk

    def _proc(self, pk, body):
        return self.client.post(f"/api/purchasing/requests/{pk}/procurement/", body, format="json")

    def test_final_approval_notifies_all_active_hospital_procurement_agents(self):
        second_buyer = User.objects.create_user(
            national_code="7000000003", password=PASSWORD, first_name="کارپرداز", last_name="دوم",
            hospital=self.h, approval_status="approved", approved_role="normal_user",
        )
        HospitalRole.objects.create(
            user=second_buyer, hospital=self.h, role=HospitalRole.Role.PROCUREMENT_AGENT,
        )
        inactive_buyer = User.objects.create_user(
            national_code="7000000004", password=PASSWORD, first_name="کارپرداز", last_name="غیرفعال",
            hospital=self.h, approval_status="approved", is_active=False,
        )
        HospitalRole.objects.create(
            user=inactive_buyer, hospital=self.h, role=HospitalRole.Role.PROCUREMENT_AGENT,
        )
        other_hospital = Hospital.objects.create(name="بیمارستان دیگر", code="PR2")
        other_buyer = User.objects.create_user(
            national_code="7000000005", password=PASSWORD, first_name="کارپرداز", last_name="دیگر",
            hospital=other_hospital, approval_status="approved", approved_role="normal_user",
        )
        HospitalRole.objects.create(
            user=other_buyer, hospital=other_hospital, role=HospitalRole.Role.PROCUREMENT_AGENT,
        )

        pk = self._approved_request()
        expected_text = f"درخواست «کاغذ» برای کارپردازی آماده است."
        self.assertEqual(
            Notification.objects.filter(recipient=self.buyer, message=expected_text).count(), 1
        )
        self.assertEqual(
            Notification.objects.filter(recipient=second_buyer, message=expected_text).count(), 1
        )
        self.assertFalse(Notification.objects.filter(recipient=inactive_buyer, message=expected_text).exists())
        self.assertFalse(Notification.objects.filter(recipient=other_buyer, message=expected_text).exists())

    def test_full_procurement_cycle(self):
        pk = self._approved_request()
        self.client.force_login(self.buyer)
        self.assertEqual(self._proc(pk, {"kind": "purchase_status", "text": "خرید شد"}).status_code, 200)
        self.assertEqual(self._proc(pk, {"kind": "progress", "percent": 50}).status_code, 200)
        self.assertEqual(self._proc(pk, {"kind": "delivery_partial", "text": "نیمی"}).status_code, 200)
        res = self._proc(pk, {"kind": "delivery_full", "text": "کامل"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["procurement_status"], "delivered_full")
        self.assertEqual(res.data["progress_percent"], 100)
        self.assertEqual(self._proc(pk, {"kind": "progress", "percent": 60}).status_code, 400)
        self.assertEqual(self._proc(pk, {"kind": "note", "text": "یادداشت"}).status_code, 200)

    def test_workflow_status_can_be_revised_and_is_audited(self):
        pk = self._approved_request()
        self.client.force_login(self.buyer)
        statuses = [
            ("no_budget", "فعلاً اعتبار کافی نیست"),
            ("in_progress", "اعتبار تأمین شد و خرید آغاز شد"),
            ("purchased", "خرید انجام شد"),
            ("delivered_full", "کالا به انبار تحویل شد"),
        ]
        for status, explanation in statuses:
            response = self._proc(pk, {
                "kind": "workflow_status", "status": status, "text": explanation,
            })
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(response.data["procurement_status"], status)
        entries = response.data["procurement_entries"]
        self.assertEqual(entries[-1]["status"], "delivered_full")
        self.assertEqual(entries[-1]["text"], "کالا به انبار تحویل شد")
        self.client.force_login(self.user)
        requester_view = self.client.get(f"/api/purchasing/requests/{pk}/")
        self.assertEqual(requester_view.status_code, 200)
        self.assertEqual(requester_view.data["procurement_status"], "delivered_full")
        self.assertEqual(requester_view.data["procurement_entries"][-1]["author_name"], "خ ر")

    def test_only_purchaser_of_hospital_can_record(self):
        pk = self._approved_request()
        self.client.force_login(self.user)
        self.assertEqual(self._proc(pk, {"kind": "note", "text": "x"}).status_code, 403)
        self.client.force_login(self.approvers[0])
        self.assertEqual(self._proc(pk, {"kind": "note", "text": "x"}).status_code, 403)

    def test_buyer_cannot_see_request_before_final_approval(self):
        self.client.force_login(self.user)
        res = self.client.post("/api/purchasing/requests/", {
            "unit": self.unit.pk, "subject": "کاغذ", "description": "",
            "items": [{"name": "کاغذ", "quantity": "2", "unit_of_measure": "بسته"}],
        }, format="json")
        pk = res.data["id"]
        self.client.post(f"/api/purchasing/requests/{pk}/submit/")
        self.client.force_login(self.buyer)
        self.assertEqual(self._proc(pk, {"kind": "note", "text": "x"}).status_code, 404)



class ReportTests(TestCase):
    def setUp(self):
        self.h1 = Hospital.objects.create(name="بیمارستان گزارش ۱", code="RP1")
        self.h2 = Hospital.objects.create(name="بیمارستان گزارش ۲", code="RP2")
        self.u1 = OrgUnit.objects.create(hospital=self.h1, name="واحد", code="RPU1")
        self.u2 = OrgUnit.objects.create(hospital=self.h2, name="واحد", code="RPU2")
        self.req1 = User.objects.create_user(
            national_code="8000000001", password=PASSWORD, first_name="ن", last_name="ن",
            hospital=self.h1, approval_status="approved",
        )
        add_membership(user=self.req1, unit=self.u1, is_primary=True)
        self.req1.signature.save("sig.png", ContentFile(PNG), save=True)
        self.req2 = User.objects.create_user(
            national_code="8000000002", password=PASSWORD, first_name="ن", last_name="ن",
            hospital=self.h2, approval_status="approved",
        )
        add_membership(user=self.req2, unit=self.u2, is_primary=True)
        self.req2.signature.save("sig.png", ContentFile(PNG), save=True)
        self.gm = User.objects.create_user(
            national_code="8000000003", password=PASSWORD, first_name="م", last_name="ک",
            is_general_manager=True, approval_status="approved",
        )
        self.lm1 = User.objects.create_user(
            national_code="8000000004", password=PASSWORD, first_name="م", last_name="ا",
            approval_status="approved",
        )
        HospitalRole.objects.create(user=self.lm1, hospital=self.h1)
        for i in range(3):
            u = User.objects.create_user(
                national_code=f"830000000{i}", password=PASSWORD, first_name="ت", last_name=str(i),
                hospital=self.h1, approval_status="approved",
            )
            u.signature.save("sig.png", ContentFile(PNG), save=True)
            ApprovalChainStep.objects.create(hospital=self.h1, order=i + 1, approver=u, label=f"مرحله {i + 1}")
        self.client = APIClient()
        self.client.force_login(self.req1)
        res = self.client.post("/api/purchasing/requests/", {
            "unit": self.u1.pk, "subject": "کاغذ", "description": "",
            "items": [{"name": "کاغذ", "quantity": "2", "unit_of_measure": "بسته"}],
        }, format="json")
        self.client.post(f"/api/purchasing/requests/{res.data['id']}/submit/")

    def test_gm_sees_all_hospitals_manager_sees_own(self):
        self.client.force_login(self.gm)
        res = self.client.get("/api/purchasing/reports/summary/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["total"], 1)
        self.client.force_login(self.lm1)
        self.assertEqual(self.client.get("/api/purchasing/reports/summary/").data["total"], 1)
        res = self.client.get(f"/api/purchasing/reports/summary/?hospital={self.h2.pk}")
        self.assertEqual(res.status_code, 403)

    def test_summary_uses_current_procurement_status_labels(self):
        req = PurchaseRequest.objects.get(requester=self.req1)
        req.procurement_status = "no_budget"
        req.save(update_fields=["procurement_status"])
        self.client.force_login(self.gm)
        response = self.client.get("/api/purchasing/reports/summary/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["by_procurement"]["درخواست بودجه کافی ندارد"], 1)

    def test_export_is_excel_file(self):
        self.client.force_login(self.gm)
        res = self.client.get("/api/purchasing/reports/export/")
        self.assertEqual(res.status_code, 200)
        self.assertIn("spreadsheetml", res["Content-Type"])
        self.assertTrue(res.content.startswith(b"PK"))

    def test_excel_export_escapes_formula_like_user_text(self):
        from io import BytesIO
        from openpyxl import load_workbook

        req = PurchaseRequest.objects.get(requester=self.req1)
        req.subject = chr(61) + "1+1"
        req.save(update_fields=["subject"])
        self.client.force_login(self.gm)
        response = self.client.get("/api/purchasing/reports/export/")
        workbook = load_workbook(BytesIO(response.content), data_only=False)
        cell = workbook.active["F2"]
        self.assertEqual(cell.value, chr(39) + chr(61) + "1+1")
        self.assertNotEqual(cell.data_type, "f")

    def test_reversed_date_range_is_rejected(self):
        self.client.force_login(self.gm)
        response = self.client.get(
            "/api/purchasing/reports/summary/?from=1405/08/25&to=1405/08/24"
        )
        self.assertEqual(response.status_code, 400)
    def test_bad_date_is_rejected(self):
        self.client.force_login(self.gm)
        self.assertEqual(self.client.get("/api/purchasing/reports/summary/?from=2026-11-15").status_code, 400)

    def test_jalali_round_trip(self):
        from datetime import date
        from .jalali import jalali_to_gregorian
        self.assertEqual(jalali_to_gregorian(1405, 8, 24), (2026, 11, 15))
        self.assertEqual(jalali_to_gregorian(1405, 1, 1), (2026, 3, 21))
        self.assertEqual(date(*jalali_to_gregorian(1404, 1, 1)), date(2025, 3, 21))


class AttachmentTests(TestCase):
    def setUp(self):
        self.h = Hospital.objects.create(name="بیمارستان ضمیمه", code="ATT1")
        self.unit = OrgUnit.objects.create(hospital=self.h, name="واحد", code="ATTU1")
        self.requester = User.objects.create_user(
            national_code="5000000001", password=PASSWORD, first_name="د", last_name="خ",
            hospital=self.h, approval_status="approved",
        )
        add_membership(user=self.requester, unit=self.unit, is_primary=True)
        self.requester.signature.save('sig.png', ContentFile(PNG), save=True)
        self.approver = User.objects.create_user(
            national_code="5000000002", password=PASSWORD, first_name="ت", last_name="ک",
            hospital=self.h, approval_status="approved",
        )
        self.approver.signature.save('sig.png', ContentFile(PNG), save=True)
        self.outsider = User.objects.create_user(
            national_code="5000000003", password=PASSWORD, first_name="د", last_name="ر",
            hospital=self.h, approval_status="approved",
        )
        self.future_approver = None
        for i in range(3):
            if i == 0:
                chain_approver = self.approver
            else:
                chain_approver = User.objects.create_user(
                    national_code=f"500000001{i}", password=PASSWORD, first_name="ت", last_name=str(i),
                    hospital=self.h, approval_status="approved",
                )
                chain_approver.signature.save("sig.png", ContentFile(PNG), save=True)
            if i == 1:
                self.future_approver = chain_approver
            ApprovalChainStep.objects.create(hospital=self.h, order=i + 1, approver=chain_approver)
        self.client = APIClient()
        self.client.force_authenticate(self.requester)
        self.req = self.client.post("/api/purchasing/requests/", {
            "unit": self.unit.pk, "subject": "خرید", "description": "",
            "items": [{"name": "قلم", "quantity": "1", "unit_of_measure": "عدد"}],
        }, format="json").data
        submit_res = self.client.post(f"/api/purchasing/requests/{self.req['id']}/submit/")
        self.assertEqual(submit_res.status_code, 200, submit_res.data)

    def _upload(self, client, content=PNG, name="a.png"):
        return client.post(
            f"/api/purchasing/requests/{self.req['id']}/attachments/",
            {"file": ContentFile(content, name=name)}, format="multipart",
        )

    def test_requester_can_upload_and_download(self):
        res = self._upload(self.client)
        self.assertEqual(res.status_code, 201, res.data)
        att_id = res.data["id"]
        dl = self.client.get(f"/api/purchasing/attachments/{att_id}/")
        self.assertEqual(dl.status_code, 200)

    def test_active_hospital_procurement_agent_can_view_and_download_only_after_final_approval(self):
        from .models import PurchaseAttachment

        uploaded = self._upload(self.client)
        self.assertEqual(uploaded.status_code, 201, uploaded.data)
        attachment_id = uploaded.data["id"]
        buyer = User.objects.create_user(
            national_code="5000000090", password=PASSWORD, first_name="کارپرداز", last_name="بیمارستان",
            hospital=self.h, approval_status="approved",
        )
        role = HospitalRole.objects.create(
            user=buyer, hospital=self.h, role=HospitalRole.Role.PROCUREMENT_AGENT,
        )
        c = APIClient()
        c.force_authenticate(buyer)

        # تا پیش از آخرین تأیید، کارپرداز نباید به ضمائم دسترسی داشته باشد.
        self.assertEqual(
            c.get(f"/api/purchasing/requests/{self.req['id']}/attachments/").status_code, 403
        )
        self.assertEqual(c.get(f"/api/purchasing/attachments/{attachment_id}/").status_code, 403)
        self.assertEqual(self._upload(c).status_code, 403)

        # تمام تأییدکنندگان را از مسیر واقعی API عبور می‌دهیم.
        approvals = list(
            PurchaseApproval.objects.filter(request_id=self.req["id"], cycle=1, order__gt=0).order_by("order")
        )
        for approval in approvals:
            signer = APIClient()
            signer.force_authenticate(approval.approver)
            result = signer.post(
                f"/api/purchasing/requests/{self.req['id']}/approve/", {}, format="json"
            )
            self.assertEqual(result.status_code, 200, result.data)

        listing = c.get(f"/api/purchasing/requests/{self.req['id']}/attachments/")
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.data[0]["uploaded_by"], self.requester.pk)
        self.assertEqual(c.get(f"/api/purchasing/attachments/{attachment_id}/").status_code, 200)
        self.assertEqual(self._upload(c).status_code, 403)
        # کارپرداز اجازه حذف فایل ثبت‌کننده را ندارد.
        self.assertEqual(c.delete(f"/api/purchasing/attachments/{attachment_id}/").status_code, 403)

        # غیرفعال‌کردن نقش باید بلافاصله دسترسی را قطع کند.
        role.is_active = False
        role.save(update_fields=["is_active"])
        self.assertEqual(
            c.get(f"/api/purchasing/requests/{self.req['id']}/attachments/").status_code, 403
        )
        self.assertEqual(c.get(f"/api/purchasing/attachments/{attachment_id}/").status_code, 403)

        # فایل همچنان متعلق به درخواست اصلی است و حذف نشده است.
        self.assertTrue(PurchaseAttachment.objects.filter(pk=attachment_id).exists())

    def test_outsider_cannot_see_or_upload(self):
        self._upload(self.client)
        c = APIClient()
        c.force_authenticate(self.outsider)
        self.assertEqual(c.get(f"/api/purchasing/requests/{self.req['id']}/attachments/").status_code, 403)
        self.assertEqual(self._upload(c).status_code, 403)

    def test_approver_can_access_download_cannot_delete_others_file(self):
        res = self._upload(self.client)
        att_id = res.data["id"]
        c = APIClient()
        c.force_authenticate(self.approver)
        self.assertEqual(c.get(f"/api/purchasing/requests/{self.req['id']}/attachments/").status_code, 200)
        self.assertEqual(c.get(f"/api/purchasing/attachments/{att_id}/").status_code, 200)
        self.assertEqual(c.delete(f"/api/purchasing/attachments/{att_id}/").status_code, 403)
        future = APIClient()
        future.force_authenticate(self.future_approver)
        self.assertEqual(future.get(f"/api/purchasing/requests/{self.req['id']}/attachments/").status_code, 403)
        c.force_authenticate(self.approver)
        self.assertEqual(c.post(
            f"/api/purchasing/requests/{self.req['id']}/approve/", {}, format="json"
        ).status_code, 200)
        self.assertEqual(c.get(f"/api/purchasing/requests/{self.req['id']}/attachments/").status_code, 200)
        self.assertEqual(future.get(f"/api/purchasing/requests/{self.req['id']}/attachments/").status_code, 200)
        self.client.force_authenticate(self.requester)
        self.assertEqual(self.client.delete(f"/api/purchasing/attachments/{att_id}/").status_code, 204)

    def test_attachment_file_is_removed_when_request_is_deleted(self):
        from .models import PurchaseAttachment

        res = self._upload(self.client)
        attachment = PurchaseAttachment.objects.get(pk=res.data["id"])
        stored_name = attachment.file.name
        storage = attachment.file.storage
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.delete(f"/api/purchasing/requests/{self.req['id']}/")
        self.assertEqual(response.status_code, 204)
        self.assertFalse(storage.exists(stored_name))
    def test_rejects_disguised_and_oversized_file(self):
        res = self._upload(self.client, content=b"not a real png", name="fake.png")
        self.assertEqual(res.status_code, 400)
        res = self._upload(self.client, content=b"MZ" + b"0" * 10, name="virus.exe")
        self.assertEqual(res.status_code, 400)

    def test_referred_expert_can_access_attachments(self):
        from .models import ExpertReferral, PurchaseApproval

        res = self._upload(self.client)
        att_id = res.data["id"]
        expert = User.objects.create_user(
            national_code="5000000004", password=PASSWORD, first_name="ک", last_name="ت",
            hospital=self.h, approval_status="approved",
        )
        approval = PurchaseApproval.objects.get(
            request_id=self.req["id"], cycle=1, order=1, approver=self.approver,
        )
        ExpertReferral.objects.create(approval=approval, expert=expert, referred_by=self.approver)
        c = APIClient()
        c.force_authenticate(expert)
        self.assertEqual(c.get(f"/api/purchasing/requests/{self.req['id']}/attachments/").status_code, 200)
        self.assertEqual(c.get(f"/api/purchasing/attachments/{att_id}/").status_code, 200)
        self.assertEqual(c.delete(f"/api/purchasing/attachments/{att_id}/").status_code, 403)

    def test_max_ten_attachments(self):
        for i in range(10):
            self.assertEqual(self._upload(self.client, name=f"f{i}.png").status_code, 201)
        self.assertEqual(self._upload(self.client, name="f11.png").status_code, 400)



class PreApprovalReviewTests(TestCase):
    def setUp(self):
        from .models import PreApprovalReview

        self.hospital = Hospital.objects.create(name="بیمارستان بررسی", code="PRE1")
        self.unit = OrgUnit.objects.create(hospital=self.hospital, name="واحد", code="PREU1")
        self.requester = User.objects.create_user(
            national_code="9100000001", password=PASSWORD, first_name="ثبت", last_name="کننده",
            hospital=self.hospital, approval_status="approved",
        )
        add_membership(user=self.requester, unit=self.unit, is_primary=True)
        self.requester.signature.save("sig.png", ContentFile(PNG), save=True)
        self.approvers = []
        for i in range(3):
            user = User.objects.create_user(
                national_code=f"910000000{i + 2}", password=PASSWORD, first_name="تأیید", last_name=str(i + 1),
                hospital=self.hospital, approval_status="approved",
            )
            user.signature.save("sig.png", ContentFile(PNG), save=True)
            ApprovalChainStep.objects.create(hospital=self.hospital, order=i + 1, approver=user)
            self.approvers.append(user)
        self.reviewers = []
        for i in range(2):
            user = User.objects.create_user(
                national_code=f"920000000{i + 1}", password=PASSWORD, first_name="کارشناس", last_name=str(i + 1),
                hospital=self.hospital, approval_status="approved", approved_role="normal_user",
            )
            user.signature.save("sig.png", ContentFile(PNG), save=True)
            self.reviewers.append(user)
        self.client = APIClient()
        self.client.force_authenticate(self.requester)
        created = self.client.post("/api/purchasing/requests/", {
            "unit": self.unit.pk, "subject": "درخواست آزمایشی", "description": "",
            "items": [{"name": "تجهیزات", "quantity": "1", "unit_of_measure": "عدد"}],
        }, format="json")
        self.request_id = created.data["id"]
        submitted = self.client.post(f"/api/purchasing/requests/{self.request_id}/submit/")
        self.assertEqual(submitted.status_code, 200, submitted.data)

    def test_pre_reviewers_sign_in_selected_order_then_first_approver(self):
        from .models import PreApprovalReview

        self.client.force_authenticate(self.approvers[0])
        candidates = self.client.get(
            f"/api/purchasing/requests/{self.request_id}/reviewer-candidates/"
        )
        self.assertEqual(candidates.status_code, 200)
        selected = self.client.post(
            f"/api/purchasing/requests/{self.request_id}/select-pre-reviewers/",
            {"reviewers": [self.reviewers[1].pk, self.reviewers[0].pk]}, format="json",
        )
        self.assertEqual(selected.status_code, 200, selected.data)
        self.assertEqual(
            list(PreApprovalReview.objects.filter(request_id=self.request_id).values_list("reviewer_id", flat=True)),
            [self.reviewers[1].pk, self.reviewers[0].pk],
        )
        blocked = self.client.post(f"/api/purchasing/requests/{self.request_id}/approve/", {}, format="json")
        self.assertEqual(blocked.status_code, 400)

        self.client.force_authenticate(self.reviewers[1])
        self.assertEqual(self.client.get(f"/api/purchasing/requests/{self.request_id}/").status_code, 200)
        self.assertEqual(self.client.post(
            f"/api/purchasing/requests/{self.request_id}/sign-pre-review/", {}, format="json"
        ).status_code, 200)

        self.client.force_authenticate(self.approvers[0])
        blocked = self.client.post(f"/api/purchasing/requests/{self.request_id}/approve/", {}, format="json")
        self.assertEqual(blocked.status_code, 400)

        self.client.force_authenticate(self.reviewers[0])
        self.assertEqual(self.client.post(
            f"/api/purchasing/requests/{self.request_id}/sign-pre-review/", {}, format="json"
        ).status_code, 200)

        self.client.force_authenticate(self.approvers[0])
        approved = self.client.post(
            f"/api/purchasing/requests/{self.request_id}/approve/", {}, format="json"
        )
        self.assertEqual(approved.status_code, 200, approved.data)
        names = [row["name"] for row in approved.data["signatures"]]
        self.assertEqual(names[:4], [
            "ثبت کننده", "کارشناس 2", "کارشناس 1", "تأیید 1",
        ])
        printed = self.client.get(
            f"/api/purchasing/requests/{self.request_id}/print/?copy=store"
        )
        self.assertEqual(printed.status_code, 200)
        html = printed.content.decode()
        self.assertIn("کارشناس 2", html)
        self.assertIn("کارشناس 1", html)
        self.assertNotIn("ساعت امضا", html)

    def test_user_in_main_chain_is_rejected_with_stage_number(self):
        chain_user = User.objects.create_user(
            national_code="9300000001", password=PASSWORD, first_name="عضو", last_name="زنجیره",
            hospital=self.hospital, approval_status="approved", approved_role="normal_user",
        )
        chain_user.signature.save("sig.png", ContentFile(PNG), save=True)
        from .models import PurchaseApproval
        PurchaseApproval.objects.filter(request_id=self.request_id, cycle=1, order=2).update(approver=chain_user)
        self.client.force_authenticate(self.approvers[0])
        response = self.client.post(
            f"/api/purchasing/requests/{self.request_id}/select-pre-reviewers/",
            {"reviewers": [chain_user.pk]}, format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("مرحلهٔ 2", str(response.data))
