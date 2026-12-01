import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.test import Client, TestCase
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from accounts.models import User


class BackupAdminAccessTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            national_code="7100000001", password="Strong-pass-123",
            first_name="مدیر", last_name="اصلی", is_superuser=True,
            is_staff=True, is_active=True, approval_status="approved",
        )
        self.normal = User.objects.create_user(
            national_code="7100000002", password="Strong-pass-123",
            first_name="کاربر", last_name="عادی", is_active=True,
            approval_status="approved",
        )

    def test_backup_page_is_superuser_only(self):
        client = Client()
        self.assertEqual(client.get("/ui/admin/backups/").status_code, 302)
        client.force_login(self.normal)
        self.assertEqual(client.get("/ui/admin/backups/").status_code, 302)
        client.force_login(self.admin)
        self.assertEqual(client.get("/ui/admin/backups/").status_code, 200)

    def test_backup_api_is_superuser_only(self):
        api = APIClient()
        api.force_authenticate(self.normal)
        self.assertEqual(api.get("/api/accounts/backups/").status_code, 403)
        api.force_authenticate(self.admin)
        with tempfile.TemporaryDirectory() as folder:
            with patch.dict(os.environ, {"BACKUP_DIR": folder, "BACKUP_OFFSITE_DIR": ""}, clear=False):
                response = api.get("/api/accounts/backups/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["backups"], [])

    def test_upload_rejects_wrong_extension(self):
        api = APIClient()
        api.force_authenticate(self.admin)
        response = api.post(
            "/api/accounts/backups/upload/",
            {"backup_file": SimpleUploadedFile("not-a-backup.zip", b"test")},
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)

    def test_upload_requires_encryption_key_and_removes_invalid_upload(self):
        api = APIClient()
        api.force_authenticate(self.admin)
        with tempfile.TemporaryDirectory() as folder:
            env = {"BACKUP_DIR": folder}
            with patch.dict(os.environ, env, clear=False):
                os.environ.pop("BACKUP_ENCRYPTION_KEY", None)
                response = api.post(
                    "/api/accounts/backups/upload/",
                    {"backup_file": SimpleUploadedFile("backup.upbk", b"not-encrypted")},
                    format="multipart",
                )
                self.assertEqual(response.status_code, 400)
                self.assertEqual(list(Path(folder).glob("*.upbk")), [])

    def test_restore_requires_exact_confirmation_before_any_action(self):
        api = APIClient()
        api.force_authenticate(self.admin)
        response = api.post(
            "/api/accounts/backups/restore/",
            {"name": "missing.upbk", "source": "local", "confirmation": "yes"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("بازیابی", response.data["detail"])
