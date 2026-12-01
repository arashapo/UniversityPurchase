import os
import tempfile
from pathlib import Path
import tarfile
from django.core.management import call_command,CommandError
from django.test import SimpleTestCase,override_settings
from accounts.management.commands.restore_backup import _extract_media


class BackupCommandTests(SimpleTestCase):
    @override_settings(BASE_DIR=Path.cwd(),MEDIA_ROOT=Path.cwd()/"media")
    def test_backup_refuses_to_run_without_encryption_key(self):
        old=os.environ.pop("BACKUP_ENCRYPTION_KEY",None)
        try:
            with self.assertRaises(CommandError): call_command("backup_db")
        finally:
            if old is not None: os.environ["BACKUP_ENCRYPTION_KEY"]=old

    def test_restore_requires_explicit_confirmation(self):
        with self.assertRaises(CommandError):
            call_command("restore_backup", "not-a-backup.upbk")

    def test_restore_rejects_media_path_traversal(self):
        with tempfile.TemporaryDirectory() as folder:
            archive_path = Path(folder) / "bad.tar.gz"
            with tarfile.open(archive_path, "w:gz") as archive:
                member = tarfile.TarInfo("media/../../outside.txt")
                member.size = 1
                import io
                archive.addfile(member, io.BytesIO(b"x"))
            with self.assertRaises(CommandError):
                _extract_media(archive_path, Path(folder) / "restore")


    def test_restore_rejects_windows_backslash_path_traversal(self):
        with tempfile.TemporaryDirectory() as folder:
            archive_path = Path(folder) / "bad-windows.tar.gz"
            with tarfile.open(archive_path, "w:gz") as archive:
                member = tarfile.TarInfo(r"media\..\..\outside.txt")
                member.size = 1
                import io
                archive.addfile(member, io.BytesIO(b"x"))
            with self.assertRaises(CommandError):
                _extract_media(archive_path, Path(folder) / "restore")
