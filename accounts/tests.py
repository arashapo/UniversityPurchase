from datetime import timedelta

from django.test import Client, TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from organization.models import Hospital, HospitalRole, OrgUnit, UnitMembership

from .models import User

PASSWORD = "Strong-pass-123"


def rows(res):
    data = res.data
    return data["results"] if isinstance(data, dict) and "results" in data else data


class AccountTests(TestCase):
    def setUp(self):
        self.gm = User.objects.create_user(
            national_code="1000000001", password=PASSWORD, first_name="م", last_name="ک",
            is_general_manager=True, approval_status="approved",
        )
        self.h1 = Hospital.objects.create(name="بیمارستان یک", code="H1")
        self.h2 = Hospital.objects.create(name="بیمارستان دو", code="H2")
        self.u1 = OrgUnit.objects.create(hospital=self.h1, name="واحد یک", code="U1")
        self.u2 = OrgUnit.objects.create(hospital=self.h2, name="واحد دو", code="U2")
        self.lm = User.objects.create_user(
            national_code="1000000002", password=PASSWORD, first_name="م", last_name="ل",
            approval_status="approved",
        )
        HospitalRole.objects.create(user=self.lm, hospital=self.h1)
        self.client = APIClient()

    def _register(self, nc, hospital, unit):
        res = APIClient().post("/api/accounts/register/", {
            "national_code": nc, "first_name": "ن", "last_name": "ن", "password": PASSWORD,
            "hospital": hospital.pk, "primary_unit": unit.pk, "requested_role": "normal_user",
        }, format="json")
        self.assertEqual(res.status_code, 201, res.data)
        return User.objects.get(national_code=nc)

    def _approved(self, nc, hospital):
        return User.objects.create_user(
            national_code=nc, password=PASSWORD, first_name="ن", last_name="ن",
            hospital=hospital, approval_status="approved",
        )

    def _login(self, nc, password):
        client = APIClient()
        self.assertEqual(client.get("/api/accounts/captcha/").status_code, 200)
        answer = client.session["login_captcha_answer"]
        return client.post("/api/accounts/login/", {
            "national_code": nc, "password": password, "captcha_answer": answer
        }, format="json")

    def test_login_captcha_is_required_and_one_time(self):
        client = APIClient()
        missing = client.post("/api/accounts/login/", {
            "national_code": self.gm.national_code, "password": PASSWORD
        }, format="json")
        self.assertEqual(missing.status_code, 400)
        self.assertEqual(client.get("/api/accounts/captcha/").status_code, 200)
        wrong = client.post("/api/accounts/login/", {
            "national_code": self.gm.national_code, "password": PASSWORD, "captcha_answer": "00"
        }, format="json")
        self.assertEqual(wrong.status_code, 400)
        self.assertEqual(client.get("/api/accounts/captcha/").status_code, 200)
        answer = client.session["login_captcha_answer"]
        ok = client.post("/api/accounts/login/", {
            "national_code": self.gm.national_code, "password": PASSWORD, "captcha_answer": answer
        }, format="json")
        self.assertEqual(ok.status_code, 200)

    def test_register_creates_pending_user_with_primary_membership(self):
        p = self._register("2000000001", self.h1, self.u1)
        self.assertEqual(p.approval_status, "pending")
        self.assertTrue(UnitMembership.objects.filter(user=p, unit=self.u1, is_primary=True, is_active=True).exists())
        self.assertEqual(self._login("2000000001", PASSWORD).status_code, 403)

    def test_pending_user_blocked_from_org_but_sees_me(self):
        p = self._register("2000000001", self.h1, self.u1)
        self.client.force_login(p)
        self.assertEqual(self.client.get("/api/org/hospitals/").status_code, 403)
        self.assertEqual(self.client.get("/api/accounts/me/").status_code, 200)

    def test_manager_approves_only_own_hospital(self):
        p1 = self._register("2000000001", self.h1, self.u1)
        p2 = self._register("2000000002", self.h2, self.u2)
        self.client.force_login(self.lm)
        res = self.client.get("/api/accounts/users/?status=pending")
        ids = [r["id"] for r in rows(res)]
        self.assertIn(p1.pk, ids)
        self.assertNotIn(p2.pk, ids)
        res = self.client.post(f"/api/accounts/users/{p2.pk}/approve/", {"approved_role": "normal_user"}, format="json")
        self.assertEqual(res.status_code, 404)
        res = self.client.post(f"/api/accounts/users/{p1.pk}/approve/", {"approved_role": "purchaser"}, format="json")
        self.assertEqual(res.status_code, 200)
        p1.refresh_from_db()
        self.assertEqual(p1.approval_status, "approved")
        self.assertEqual(p1.approved_role, "purchaser")
        self.assertEqual(
            self.client.post(f"/api/accounts/users/{p1.pk}/reject/", {"reason": "آزمایش"}, format="json").status_code,
            400,
        )
        self.assertEqual(
            self.client.post(f"/api/accounts/users/{p1.pk}/approve/", {"approved_role": "normal_user"}, format="json").status_code,
            400,
        )

    def test_eight_failures_lock_for_ten_minutes(self):
        u = self._approved("3000000001", self.h1)
        for _ in range(7):
            self.assertEqual(self._login("3000000001", "wrong-pass").status_code, 400)
        self.assertEqual(self._login("3000000001", "wrong-pass").status_code, 400)
        u.refresh_from_db()
        self.assertIsNotNone(u.locked_until)
        self.assertEqual(self._login("3000000001", PASSWORD).status_code, 423)
        u.locked_until = timezone.now() - timedelta(minutes=1)
        u.save()
        self.assertEqual(self._login("3000000001", PASSWORD).status_code, 200)

    def test_manual_lock_and_unlock(self):
        u = self._approved("3000000002", self.h1)
        self.client.force_login(self.lm)
        self.assertEqual(self.client.post(f"/api/accounts/users/{u.pk}/lock/").status_code, 200)
        self.assertEqual(self._login("3000000002", PASSWORD).status_code, 423)
        self.assertEqual(self.client.post(f"/api/accounts/users/{u.pk}/unlock/").status_code, 200)
        self.assertEqual(self._login("3000000002", PASSWORD).status_code, 200)

    def test_reset_password_forces_change_before_features(self):
        u = self._approved("3000000003", self.h1)
        self.client.force_login(self.lm)
        res = self.client.post(f"/api/accounts/users/{u.pk}/reset-password/")
        self.assertEqual(res.status_code, 200)
        temp = res.data["temporary_password"]

        user_client = APIClient()
        self.assertEqual(user_client.get("/api/accounts/captcha/").status_code, 200)
        captcha_answer = user_client.session["login_captcha_answer"]
        self.assertEqual(user_client.post("/api/accounts/login/", {
            "national_code": "3000000003", "password": temp, "captcha_answer": captcha_answer
        }, format="json").status_code, 200)
        self.assertEqual(user_client.get("/api/org/hospitals/").status_code, 403)
        self.assertEqual(user_client.get("/api/accounts/me/").status_code, 200)
        res = user_client.post("/api/accounts/change-password/", {"old_password": temp, "new_password": "Another-pass-456"}, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(user_client.get("/api/org/hospitals/").status_code, 200)

    def test_deactivate_blocks_login_and_keeps_record(self):
        u = self._approved("3000000004", self.h1)
        self.client.force_login(self.lm)
        self.assertEqual(self.client.post(f"/api/accounts/users/{u.pk}/deactivate/").status_code, 200)
        self.assertEqual(self._login("3000000004", PASSWORD).status_code, 403)
        self.assertTrue(User.objects.filter(pk=u.pk).exists())


class DeleteUserTests(TestCase):
    def setUp(self):
        self.h = Hospital.objects.create(name="بیمارستان حذف", code="DEL1")
        self.h2 = Hospital.objects.create(name="بیمارستان دیگر", code="DEL2")
        self.unit = OrgUnit.objects.create(hospital=self.h, name="واحد", code="DU1")
        mk = lambda nc, **kw: User.objects.create_user(
            national_code=nc, password=PASSWORD, first_name="ن", last_name=nc, approval_status="approved", **kw)
        self.gm = mk("3000000001", is_general_manager=True)
        self.lm = mk("3000000002", hospital=self.h)
        HospitalRole.objects.create(user=self.lm, hospital=self.h)
        self.member = mk("3000000003", hospital=self.h)
        UnitMembership.objects.create(user=self.member, unit=self.unit, is_primary=True)
        self.outsider = mk("3000000004", hospital=self.h2)
        self.client = APIClient()

    def test_local_manager_deletes_own_hospital_user(self):
        self.client.force_authenticate(self.lm)
        res = self.client.delete(f"/api/accounts/users/{self.member.pk}/")
        self.assertEqual(res.status_code, 204)
        self.assertFalse(User.objects.filter(pk=self.member.pk).exists())

    def test_cannot_delete_other_hospital_self_or_gm(self):
        self.client.force_authenticate(self.lm)
        self.assertEqual(self.client.delete(f"/api/accounts/users/{self.outsider.pk}/").status_code, 404)
        self.assertEqual(self.client.delete(f"/api/accounts/users/{self.lm.pk}/").status_code, 400)
        self.client.force_authenticate(self.gm)
        self.assertEqual(self.client.delete(f"/api/accounts/users/{self.gm.pk}/").status_code, 400)

    def test_only_gm_deletes_local_manager(self):
        lm2 = User.objects.create_user(
            national_code="3000000005", password=PASSWORD, first_name="م", last_name="۲",
            hospital=self.h, approval_status="approved")
        HospitalRole.objects.create(user=lm2, hospital=self.h)
        self.client.force_authenticate(self.lm)
        self.assertEqual(self.client.delete(f"/api/accounts/users/{lm2.pk}/").status_code, 403)
        self.client.force_authenticate(self.gm)
        self.assertEqual(self.client.delete(f"/api/accounts/users/{lm2.pk}/").status_code, 204)


class AuditLogTests(TestCase):
    def test_login_is_logged_and_only_gm_reads_log(self):
        from .audit import log_action
        from .models import AuditLog

        gm = User.objects.create_user(
            national_code="6000000001", password=PASSWORD, first_name="م", last_name="ک",
            is_general_manager=True, approval_status="approved",
        )
        other = User.objects.create_user(
            national_code="6000000002", password=PASSWORD, first_name="ک", last_name="ع",
            approval_status="approved",
        )
        c = Client()
        c.get("/api/accounts/captcha/")
        captcha_answer = c.session["login_captcha_answer"]
        c.post("/api/accounts/login/", {"national_code": "6000000001", "password": PASSWORD,
                                        "captcha_answer": captcha_answer}, content_type="application/json")
        self.assertTrue(AuditLog.objects.filter(action="login_success", user=gm).exists())
        c.get("/api/accounts/captcha/")
        captcha_answer = c.session["login_captcha_answer"]
        c.post("/api/accounts/login/", {"national_code": "6000000002", "password": "wrong",
                                        "captcha_answer": captcha_answer}, content_type="application/json")
        self.assertTrue(AuditLog.objects.filter(action="login_failed").exists())

        api = APIClient()
        api.force_authenticate(other)
        self.assertEqual(api.get("/api/accounts/audit-log/").status_code, 403)
        api.force_authenticate(gm)
        self.assertEqual(api.get("/api/accounts/audit-log/").status_code, 200)


class OnlineUsersTests(TestCase):
    def test_only_gm_sees_online_count_and_login_marks_seen(self):
        gm = User.objects.create_user(
            national_code="7000000001", password=PASSWORD, first_name="م", last_name="ک",
            is_general_manager=True, approval_status="approved",
        )
        other = User.objects.create_user(
            national_code="7000000002", password=PASSWORD, first_name="ک", last_name="ع",
            approval_status="approved",
        )
        api = APIClient()
        api.force_authenticate(other)
        self.assertEqual(api.get("/api/accounts/online-users/").status_code, 403)

        c = Client()
        c.get("/api/accounts/captcha/")
        captcha_answer = c.session["login_captcha_answer"]
        c.post("/api/accounts/login/", {"national_code": "7000000002", "password": PASSWORD,
                                        "captcha_answer": captcha_answer}, content_type="application/json")
        other.refresh_from_db()
        self.assertIsNotNone(other.last_seen)

        api.force_authenticate(gm)
        res = api.get("/api/accounts/online-users/")
        self.assertEqual(res.status_code, 200)
        self.assertGreaterEqual(res.data["count"], 1)


class UserManagerValidationTests(TestCase):
    def test_create_user_validates_national_code(self):
        from django.core.exceptions import ValidationError

        with self.assertRaises(ValidationError):
            User.objects.create_user(
                national_code="123", password=PASSWORD, first_name="ن", last_name="ن",
            )

    def test_create_superuser_cannot_disable_staff_flags(self):
        with self.assertRaises(ValueError):
            User.objects.create_superuser(
                national_code="8800000001", password=PASSWORD, first_name="م", last_name="ک",
                is_staff=False,
            )
