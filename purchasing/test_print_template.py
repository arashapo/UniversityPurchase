from django.test import TestCase
from rest_framework.test import APIClient
from accounts.models import User
from organization.models import Hospital,OrgUnit
from purchasing.models import PrintTemplate
from purchasing.services import create_request

PASSWORD="Strong-pass-123"


class PrintTemplatePolicyTests(TestCase):
    def setUp(self):
        self.hospital=Hospital.objects.create(name="بیمارستان آزمایش",code="PT1")
        self.unit=OrgUnit.objects.create(hospital=self.hospital,name="واحد",code="PTU1")
        self.gm=User.objects.create_user(national_code="7000000001",password=PASSWORD,first_name="مدیر",last_name="کل",is_general_manager=True,approval_status="approved")
        self.purchaser=User.objects.create_user(national_code="7000000002",password=PASSWORD,first_name="کار",last_name="پرداز",hospital=self.hospital,approved_role="purchaser",approval_status="approved")

    def test_only_general_manager_can_read_and_edit_template(self):
        url=f"/api/purchasing/print-templates/{self.hospital.pk}/"
        api=APIClient(); api.force_authenticate(self.purchaser)
        self.assertEqual(api.get(url).status_code,403)
        self.assertEqual(api.put(url,{"header_text":"ممنوع"},format="json").status_code,403)
        api.force_authenticate(self.gm)
        self.assertEqual(api.get(url).status_code,200)
        result=api.put(url,{"header_text":"سربرگ رسمی"},format="json")
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.data["header_text"],"سربرگ رسمی")

    def test_request_keeps_template_snapshot_from_creation_time(self):
        PrintTemplate.objects.create(hospital=self.hospital,header_text="نسخه زمان ایجاد")
        req=create_request(requester=self.purchaser,unit=self.unit,subject="آزمایش",description="",items=[{"name":"قلم","quantity":"1","unit_of_measure":"عدد"}])
        self.assertEqual(req.print_snapshot["header_text"],"نسخه زمان ایجاد")
        template=PrintTemplate.objects.get(hospital=self.hospital)
        template.header_text="نسخه جدید"; template.save()
        req.refresh_from_db()
        self.assertEqual(req.print_snapshot["header_text"],"نسخه زمان ایجاد")
