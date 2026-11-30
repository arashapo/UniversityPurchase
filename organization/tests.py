from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import User

from .models import Hospital, HospitalRole, OrgUnit, UnitMembership


def rows(res):
    data = res.data
    return data["results"] if isinstance(data, dict) and "results" in data else data


class OrgTests(TestCase):
    def setUp(self):
        self.gm = self._user("1000000001", gm=True)
        self.lm = self._user("1000000002")
        self.member = self._user("1000000003")
        self.h1 = Hospital.objects.create(name="بیمارستان یک", code="H1")
        self.h2 = Hospital.objects.create(name="بیمارستان دو", code="H2")
        HospitalRole.objects.create(user=self.lm, hospital=self.h1, role=HospitalRole.Role.LOCAL_MANAGER)
        self.root1 = OrgUnit.objects.create(hospital=self.h1, name="ریشه یک", code="R1")
        self.root2 = OrgUnit.objects.create(hospital=self.h2, name="ریشه دو", code="R2")
        self.client = APIClient()

    def _user(self, national_code, gm=False):
        return User.objects.create_user(
            national_code=national_code,
            password="pass-12345",
            first_name="نام",
            last_name="خانوادگی",
            is_general_manager=gm,
            approval_status="approved",
        )

    def test_tree_and_same_hospital_rule(self):
        self.client.force_authenticate(self.gm)
        res = self.client.post(
            "/api/org/units/",
            {"hospital": self.h1.pk, "parent": self.root1.pk, "name": "فرزند", "code": "C1"},
            format="json",
        )
        self.assertEqual(res.status_code, 201)
        res = self.client.post(
            "/api/org/units/",
            {"hospital": self.h2.pk, "parent": self.root1.pk, "name": "x", "code": "X1"},
            format="json",
        )
        self.assertEqual(res.status_code, 400)

    def test_cycle_rejected(self):
        child = OrgUnit.objects.create(hospital=self.h1, parent=self.root1, name="ب", code="C2")
        self.client.force_authenticate(self.gm)
        res = self.client.patch(f"/api/org/units/{self.root1.pk}/", {"parent": child.pk}, format="json")
        self.assertEqual(res.status_code, 400)

    def test_multiple_memberships_single_primary(self):
        child = OrgUnit.objects.create(hospital=self.h1, parent=self.root1, name="ب", code="C2")
        self.client.force_authenticate(self.gm)
        r1 = self.client.post(
            "/api/org/memberships/",
            {"user": self.member.pk, "unit": self.root1.pk, "is_primary": True},
            format="json",
        )
        r2 = self.client.post(
            "/api/org/memberships/",
            {"user": self.member.pk, "unit": child.pk},
            format="json",
        )
        self.assertEqual(r1.status_code, 201)
        self.assertEqual(r2.status_code, 201)
        primaries = UnitMembership.objects.filter(user=self.member, is_primary=True, is_active=True)
        self.assertEqual(primaries.count(), 1)
        self.assertEqual(primaries.get().unit_id, self.root1.pk)

        res = self.client.post(f"/api/org/memberships/{r2.data['id']}/set-primary/")
        self.assertEqual(res.status_code, 200)
        primaries = UnitMembership.objects.filter(user=self.member, is_primary=True, is_active=True)
        self.assertEqual(primaries.count(), 1)
        self.assertEqual(primaries.get().unit_id, child.pk)

    def test_local_manager_scope(self):
        self.client.force_authenticate(self.lm)
        res = self.client.get("/api/org/hospitals/")
        self.assertEqual([h["id"] for h in rows(res)], [self.h1.pk])
        res = self.client.get(f"/api/org/units/{self.root2.pk}/")
        self.assertEqual(res.status_code, 404)
        res = self.client.post(
            "/api/org/units/", {"hospital": self.h2.pk, "name": "x", "code": "X"}, format="json"
        )
        self.assertEqual(res.status_code, 403)
        res = self.client.post(
            "/api/org/units/", {"hospital": self.h1.pk, "name": "ok", "code": "OK"}, format="json"
        )
        self.assertEqual(res.status_code, 201)

    def test_local_manager_cannot_manage_hospitals_or_roles(self):
        self.client.force_authenticate(self.lm)
        res = self.client.post("/api/org/hospitals/", {"name": "x", "code": "X"}, format="json")
        self.assertEqual(res.status_code, 403)
        res = self.client.post(
            "/api/org/local-managers/", {"user": self.member.pk, "hospital": self.h1.pk}, format="json"
        )
        self.assertEqual(res.status_code, 403)

    def test_max_two_local_managers(self):
        third = self._user("1000000005")
        self.client.force_authenticate(self.gm)
        res = self.client.post(
            "/api/org/local-managers/", {"user": self.member.pk, "hospital": self.h1.pk}, format="json"
        )
        self.assertEqual(res.status_code, 201)
        res = self.client.post(
            "/api/org/local-managers/", {"user": third.pk, "hospital": self.h1.pk}, format="json"
        )
        self.assertEqual(res.status_code, 400)

    def test_inactive_user_cannot_be_assigned_as_local_manager(self):
        inactive = self._user("1000000006")
        inactive.is_active = False
        inactive.save(update_fields=["is_active"])
        self.client.force_authenticate(self.gm)
        response = self.client.post(
            "/api/org/local-managers/",
            {"user": inactive.pk, "hospital": self.h1.pk},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
    def test_deactivate_instead_of_delete(self):
        self.client.force_authenticate(self.gm)
        child = OrgUnit.objects.create(hospital=self.h1, parent=self.root1, name="ب", code="C3")
        res = self.client.delete(f"/api/org/units/{child.pk}/")
        self.assertEqual(res.status_code, 204)
        child.refresh_from_db()
        self.assertFalse(child.is_active)

        primary = UnitMembership.objects.create(user=self.member, unit=self.root1, is_primary=True)
        res = self.client.delete(f"/api/org/memberships/{primary.pk}/")
        self.assertEqual(res.status_code, 400)
        other = UnitMembership.objects.create(user=self.member, unit=child, is_primary=False)
        self.client.post(f"/api/org/memberships/{other.pk}/set-primary/")
        res = self.client.delete(f"/api/org/memberships/{primary.pk}/")
        self.assertEqual(res.status_code, 204)
        primary.refresh_from_db()
        self.assertFalse(primary.is_active)


    def test_purchaser_role_is_hospital_scoped_and_independent(self):
        self.member.hospital = self.h1
        self.member.save(update_fields=["hospital"])
        self.client.force_authenticate(self.lm)
        response = self.client.get(f"/api/org/purchasers/?hospital={self.h1.pk}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(rows(response), [])

        response = self.client.post(
            "/api/org/purchasers/",
            {"user": self.member.pk, "hospital": self.h1.pk},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        role_id = response.data["id"]
        self.assertEqual(response.data["role"], HospitalRole.Role.PROCUREMENT_AGENT)
        self.assertEqual(self.member.approved_role, "")

        response = self.client.get(f"/api/org/purchasers/?hospital={self.h2.pk}")
        self.assertEqual(response.status_code, 403)
        response = self.client.post(f"/api/org/purchasers/{role_id}/revoke/")
        self.assertEqual(response.status_code, 204)
        role = HospitalRole.objects.get(pk=role_id)
        self.assertFalse(role.is_active)

    def test_local_manager_endpoint_does_not_expose_or_revoke_procurement_agents(self):
        self.member.hospital = self.h1
        self.member.save(update_fields=["hospital"])
        self.client.force_authenticate(self.gm)
        created = self.client.post(
            "/api/org/purchasers/",
            {"user": self.member.pk, "hospital": self.h1.pk},
            format="json",
        )
        self.assertEqual(created.status_code, 201, created.data)
        role_id = created.data["id"]
        listed = self.client.get("/api/org/local-managers/")
        self.assertEqual(listed.status_code, 200)
        self.assertNotIn(role_id, [row["id"] for row in rows(listed)])
        revoked = self.client.post(f"/api/org/local-managers/{role_id}/revoke/")
        self.assertEqual(revoked.status_code, 404)
        role = HospitalRole.objects.get(pk=role_id)
        self.assertTrue(role.is_active)

    def test_general_manager_cannot_assign_user_from_another_hospital_as_purchaser(self):
        self.member.hospital = self.h2
        self.member.save(update_fields=["hospital"])
        self.client.force_authenticate(self.gm)
        response = self.client.post(
            "/api/org/purchasers/",
            {"user": self.member.pk, "hospital": self.h1.pk},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            HospitalRole.objects.filter(
                user=self.member, role=HospitalRole.Role.PROCUREMENT_AGENT, is_active=True
            ).exists()
        )
