from django.test import Client, TestCase


class UiTests(TestCase):
    def test_pages_render(self):
        client = Client()
        for page in ["/ui/login/", "/ui/register/", "/ui/", "/ui/requests/new/",
                     "/ui/requests/view/", "/ui/reports/", "/ui/signature/",
                     "/ui/admin/users/", "/ui/admin/chain/", "/ui/admin/org/", "/ui/notifications/"]:
            self.assertEqual(client.get(page).status_code, 200, page)

    def test_login_register_and_fixed_layout_controls(self):
        login = Client().get("/ui/login/").content.decode()
        register = Client().get("/ui/register/").content.decode()
        self.assertIn("captchaAnswer", login)
        self.assertIn("/accounts/captcha/", login)
        self.assertIn("password-toggle", register)
        self.assertIn('data-target="pw2"', register)
        self.assertIn("flex-wrap:nowrap", login)
        self.assertIn("flex:0 0 272px", login)
        self.assertIn("@media(max-width:900px)", login)

    def test_public_org_list(self):
        res = Client().get("/api/accounts/public-org/")
        self.assertEqual(res.status_code, 200)
        self.assertIn("hospitals", res.json())


class ExpertListTests(TestCase):
    def test_experts_requires_login(self):
        self.assertEqual(Client().get("/api/purchasing/my-experts/").status_code, 403)


class ForgotPasswordTests(TestCase):
    def test_forgot_password_answers_same_for_unknown_code_and_is_throttled(self):
        client = Client()
        for _ in range(3):
            res = client.post(
                "/api/accounts/forgot-password/",
                {"national_code": "1234567890"},
                content_type="application/json",
            )
            self.assertEqual(res.status_code, 200)
            self.assertIn("detail", res.json())
        res = client.post(
            "/api/accounts/forgot-password/",
            {"national_code": "1234567890"},
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 429)


class AppearanceTests(TestCase):
    def setUp(self):
        from accounts.models import User
        self.gm = User.objects.create_user(
            national_code="1000000001", password="Strong-pass-123", first_name="م", last_name="ک",
            is_general_manager=True, approval_status="approved",
        )
        self.other = User.objects.create_user(
            national_code="1000000002", password="Strong-pass-123", first_name="ک", last_name="ع",
            approval_status="approved",
        )

    def test_page_only_for_general_manager(self):
        self.assertEqual(Client().get("/ui/admin/appearance/").status_code, 302)
        c = Client()
        c.force_login(self.other)
        self.assertEqual(c.get("/ui/admin/appearance/").status_code, 302)
        c.force_login(self.gm)
        self.assertEqual(c.get("/ui/admin/appearance/").status_code, 200)

    def test_theme_change_only_general_manager(self):
        from rest_framework.test import APIClient
        api = APIClient()
        self.assertEqual(api.get("/api/accounts/site-settings/").status_code, 200)
        api.force_authenticate(self.other)
        self.assertEqual(api.put("/api/accounts/site-settings/", {"theme": "dark"}, format="json").status_code, 403)
        api.force_authenticate(self.gm)
        self.assertEqual(api.put("/api/accounts/site-settings/", {"theme": "dark"}, format="json").status_code, 200)
        self.assertEqual(api.put("/api/accounts/site-settings/", {"theme": "nope"}, format="json").status_code, 400)
        self.assertIn('data-theme="dark"', Client().get("/ui/login/").content.decode())

    def test_background_upload_only_general_manager(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from rest_framework.test import APIClient
        png = b"\x89PNG\r\n\x1a\n" + b"0" * 32
        api = APIClient()
        api.force_authenticate(self.other)
        res = api.post("/api/accounts/site-settings/background/",
                       {"image": SimpleUploadedFile("b.png", png, content_type="image/png")}, format="multipart")
        self.assertEqual(res.status_code, 403)
        api.force_authenticate(self.gm)
        res = api.post("/api/accounts/site-settings/background/",
                       {"image": SimpleUploadedFile("b.png", png, content_type="image/png")}, format="multipart")
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data["has_background"])
        self.assertEqual(Client().get("/api/accounts/site-settings/background/").status_code, 200)
        self.assertEqual(api.delete("/api/accounts/site-settings/background/").data["has_background"], False)


class PrivateMediaTests(TestCase):
    def test_uploaded_media_is_not_publicly_served_in_debug(self):
        from tempfile import TemporaryDirectory
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings
        from accounts.models import User

        with TemporaryDirectory() as media_dir:
            with override_settings(MEDIA_ROOT=media_dir):
                user = User.objects.create_user(
                    national_code="9900000001", password="Test-pass-123",
                    first_name="آ", last_name="ز", approval_status="approved",
                )
                user.signature.save(
                    "private.png",
                    SimpleUploadedFile("private.png", b"private", content_type="image/png"),
                    save=True,
                )
                response = Client().get(user.signature.url)
                self.assertEqual(response.status_code, 404)



class PrintTemplatePageAccessTests(TestCase):
    def setUp(self):
        from accounts.models import User
        from organization.models import Hospital, HospitalRole
        self.hospital = Hospital.objects.create(name="بیمارستان صفحه چاپ", code="WEBPT1")
        self.gm = User.objects.create_user(
            national_code="8000000001", password="Strong-pass-123",
            first_name="مدیر", last_name="کل", is_general_manager=True,
            approval_status="approved",
        )
        self.manager = User.objects.create_user(
            national_code="8000000002", password="Strong-pass-123",
            first_name="مدیر", last_name="محلی", hospital=self.hospital,
            approval_status="approved",
        )
        HospitalRole.objects.create(
            user=self.manager, hospital=self.hospital, role=HospitalRole.Role.LOCAL_MANAGER
        )
        self.purchaser = User.objects.create_user(
            national_code="8000000003", password="Strong-pass-123",
            first_name="کار", last_name="پرداز", hospital=self.hospital,
            approval_status="approved",
        )
        HospitalRole.objects.create(
            user=self.purchaser, hospital=self.hospital,
            role=HospitalRole.Role.PROCUREMENT_AGENT,
        )
        self.other = User.objects.create_user(
            national_code="8000000004", password="Strong-pass-123",
            first_name="کاربر", last_name="عادی", hospital=self.hospital,
            approval_status="approved",
        )

    def test_only_purchaser_and_managers_can_open_page(self):
        client = Client()
        self.assertEqual(client.get("/ui/print-template/").status_code, 302)
        client.force_login(self.other)
        self.assertEqual(client.get("/ui/print-template/").status_code, 302)
        client.force_login(self.purchaser)
        self.assertEqual(client.get("/ui/print-template/").status_code, 200)
        client.force_login(self.manager)
        self.assertEqual(client.get("/ui/print-template/").status_code, 200)
        client.force_login(self.gm)
        self.assertEqual(client.get("/ui/print-template/").status_code, 200)



class SystemMonitoringAccessTests(TestCase):
    def setUp(self):
        from accounts.models import User
        self.superuser = User.objects.create_user(
            national_code="7000000001", password="Strong-pass-123",
            first_name="مدیر", last_name="اصلی", is_superuser=True,
            is_staff=True, is_active=True, approval_status="approved",
        )
        self.flag_only_manager = User.objects.create_user(
            national_code="7000000002", password="Strong-pass-123",
            first_name="مدیر", last_name="دارای پرچم", is_general_manager=True,
            is_active=True, approval_status="approved",
        )
        self.normal_user = User.objects.create_user(
            national_code="7000000003", password="Strong-pass-123",
            first_name="کاربر", last_name="عادی", is_active=True,
            approval_status="approved",
        )

    def test_monitoring_page_is_superuser_only(self):
        client = Client()
        self.assertEqual(client.get("/ui/admin/monitoring/").status_code, 302)
        client.force_login(self.flag_only_manager)
        self.assertEqual(client.get("/ui/admin/monitoring/").status_code, 302)
        client.force_login(self.normal_user)
        self.assertEqual(client.get("/ui/admin/monitoring/").status_code, 302)
        client.force_login(self.superuser)
        self.assertEqual(client.get("/ui/admin/monitoring/").status_code, 200)

    def test_monitoring_api_is_superuser_only_and_returns_lightweight_snapshot(self):
        from django.core.cache import cache
        from rest_framework.test import APIClient

        cache.delete("system_monitor_snapshot_v1")
        api = APIClient()
        self.assertEqual(api.get("/api/monitoring/").status_code, 403)
        api.force_authenticate(self.flag_only_manager)
        self.assertEqual(api.get("/api/monitoring/").status_code, 403)
        api.force_authenticate(self.normal_user)
        self.assertEqual(api.get("/api/monitoring/").status_code, 403)
        api.force_authenticate(self.superuser)
        response = api.get("/api/monitoring/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("server", response.data)
        self.assertIn("network", response.data)
        self.assertIn("database", response.data)
        self.assertIn("users", response.data)
        self.assertIn("requests", response.data)
        self.assertIn("storage", response.data)
