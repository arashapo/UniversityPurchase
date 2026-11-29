import base64
import os
import tempfile
from pathlib import Path
from django.test import SimpleTestCase
from accounts.backup_crypto import decrypt_file,encrypt_file,load_backup_key


class BackupCryptoTests(SimpleTestCase):
    def test_round_trip_and_tamper_detection(self):
        key=os.urandom(32)
        os.environ["BACKUP_ENCRYPTION_KEY"]=base64.urlsafe_b64encode(key).decode()
        try:
            with tempfile.TemporaryDirectory() as folder:
                source=Path(folder)/"plain.bin"; encrypted=Path(folder)/"backup.upbk"; restored=Path(folder)/"restored.bin"
                source.write_bytes(os.urandom(1024*1024+17))
                encrypt_file(source,encrypted,load_backup_key())
                decrypt_file(encrypted,restored,key)
                self.assertEqual(source.read_bytes(),restored.read_bytes())
                data=bytearray(encrypted.read_bytes()); data[20]^=1; encrypted.write_bytes(data)
                with self.assertRaises(Exception): decrypt_file(encrypted,restored,key)
                self.assertFalse(restored.exists())
        finally:
            os.environ.pop("BACKUP_ENCRYPTION_KEY",None)
