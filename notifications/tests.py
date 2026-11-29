from django.core.files.base import ContentFile
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import User
from organization.models import Hospital, HospitalRole, OrgUnit
from organization.services import add_membership
from purchasing.models import ApprovalChainStep

from .models import Notification

PASSWORD = "Strong-pass-123"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32


class NotificationTests(TestCase):
    def setUp(self):
        self.h = Hospital.objects.create(name="بیمارستان اعلان", code="NT1")
        self.unit = OrgUnit.objects.create(hospital=self.h, name="واحد", code="NTU1")
        self.user = User.objects.create_user(
            national_code="9100000001", password=PASSWORD, first_name="ن", last_name="ن",
            hospital=self.h, approval_status="approved",
        )
        add_membership(user=self.user, unit=self.unit, is_primary=True)
        self.user.signature.save("sig.png", ContentFile(PNG), save=True)
        self.lm = User.objects.create_user(
            national_code="9100000002", password=PASSWORD, first_name="م", last_name="ل",
            approval_status="approved",
        )
        HospitalRole.objects.create(user=self.lm, hospital=self.h)
        self.approvers = []
        for i in range(6):
            u = User.objects.create_user(
                national_code=f"910000001{i}", password=PASSWORD, first_name="ت", last_name=str(i),
                hospital=self.h, approval_status="approved",
            )
            u.signature.save("sig.png", ContentFile(PNG), save=True)
            ApprovalChainStep.objects.create(hospital=self.h, order=i + 1, approver=u, label=f"مرحله {i + 1}")
            self.approvers.append(u)
        self.client = APIClient()

    def test_submit_notifies_first_approver(self):
        self.client.force_login(self.user)
        res = self.client.post("/api/purchasing/requests/", {
            "unit": self.unit.pk, "subject": "کاغذ", "description": "",
            "items": [{"name": "کاغذ", "quantity": "2", "unit_of_measure": "بسته"}],
        }, format="json")
        self.client.post(f"/api/purchasing/requests/{res.data['id']}/submit/")
        self.client.force_login(self.approvers[0])
        data = self.client.get("/api/notifications/").data
        self.assertEqual(data["unread"], 1)
        self.assertIn("/ui/requests/view/", data["results"][0]["link"])

    def test_registration_notifies_local_manager(self):
        res = APIClient().post("/api/accounts/register/", {
            "national_code": "9100000009", "first_name": "ث", "last_name": "ج", "password": PASSWORD,
            "hospital": self.h.pk, "primary_unit": self.unit.pk, "requested_role": "normal_user",
        }, format="json")
        self.assertEqual(res.status_code, 201, res.data)
        self.client.force_login(self.lm)
        self.assertEqual(self.client.get("/api/notifications/").data["unread"], 1)

    def test_read_all_clears_unread(self):
        Notification.objects.create(recipient=self.lm, message="آزمایش")
        self.client.force_login(self.lm)
        self.assertEqual(self.client.post("/api/notifications/read-all/").status_code, 200)
        self.assertEqual(self.client.get("/api/notifications/").data["unread"], 0)
