import os
from pathlib import Path
from django.core.management import call_command,CommandError
from django.test import SimpleTestCase,override_settings


class BackupCommandTests(SimpleTestCase):
    @override_settings(BASE_DIR=Path.cwd(),MEDIA_ROOT=Path.cwd()/"media")
    def test_backup_refuses_to_run_without_encryption_key(self):
        old=os.environ.pop("BACKUP_ENCRYPTION_KEY",None)
        try:
            with self.assertRaises(CommandError): call_command("backup_db")
        finally:
            if old is not None: os.environ["BACKUP_ENCRYPTION_KEY"]=old
