import json
import os
import shutil
import subprocess
import tarfile
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from accounts.backup_crypto import encrypt_file, load_backup_key


def _pg_tool(name):
    found = shutil.which(name) or shutil.which(name + ".exe")
    if found:
        return found
    direct = Path(os.environ.get("PG_BIN", ""))
    direct_tool = direct / (name + (".exe" if os.name == "nt" else ""))
    if direct_tool.is_file():
        return str(direct_tool)
    root = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "PostgreSQL"
    if root.is_dir():
        candidates = sorted(root.glob("*/bin/" + name + (".exe" if os.name == "nt" else "")), reverse=True)
        if candidates:
            return str(candidates[0])
    raise CommandError(f"ابزار {name} پیدا نشد؛ مسیر PostgreSQL bin را به PATH یا PG_BIN اضافه کنید.")


def _database_env():
    env = os.environ.copy()
    env["PGPASSWORD"] = str(settings.DATABASES["default"].get("PASSWORD", ""))
    return env


class Command(BaseCommand):
    help = "تهیه پشتیبان رمزگذاری‌شده از PostgreSQL و فایل‌های رسانه‌ای"

    def add_arguments(self, parser):
        parser.add_argument("--retention-days", type=int, default=30)

    def handle(self, *args, **options):
        days = options["retention_days"]
        if days < 1:
            raise CommandError("مدت نگهداری باید حداقل یک روز باشد.")
        try:
            key = load_backup_key()
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        db = settings.DATABASES["default"]
        backup_dir = Path(os.environ.get("BACKUP_DIR", settings.BASE_DIR / "backups_data")).resolve()
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().astimezone().strftime("%Y%m%d_%H%M%S_%f")
        final = backup_dir / f"UniversityPurchase_{stamp}.upbk"

        try:
            with tempfile.TemporaryDirectory(prefix="universitypurchase-backup-") as temp:
                temp = Path(temp)
                dump = temp / "database.dump"
                media_tar = temp / "media.tar.gz"
                archive_path = temp / "backup.zip"
                encrypted = temp / "backup.upbk"
                cmd = [
                    _pg_tool("pg_dump"), "--format=custom", "--no-owner", "--no-privileges",
                    "--file", str(dump), "--host", str(db.get("HOST") or "localhost"),
                    "--port", str(db.get("PORT") or "5432"), "--username", str(db.get("USER") or ""),
                    str(db["NAME"]),
                ]
                subprocess.run(cmd, env=_database_env(), check=True, capture_output=True, text=True)

                media_root = Path(settings.MEDIA_ROOT).resolve()
                with tarfile.open(media_tar, "w:gz") as tar:
                    if media_root.exists():
                        if any(item.is_symlink() for item in media_root.rglob("*")):
                            raise CommandError("پوشه media دارای symlink است؛ برای پشتیبان کامل ابتدا آن را بررسی کنید.")
                        tar.add(media_root, arcname="media", recursive=True)
                    else:
                        info = tarfile.TarInfo("media")
                        info.type = tarfile.DIRTYPE
                        tar.addfile(info)

                manifest = {
                    "format": 1,
                    "created_at": timezone.now().isoformat(),
                    "database": str(db["NAME"]),
                    "includes": ["database.dump", "media.tar.gz"],
                }
                with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
                    archive.write(dump, "database.dump")
                    archive.write(media_tar, "media.tar.gz")
                    archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False))
                encrypt_file(archive_path, encrypted, key)
                # The system temp folder may be on another drive. Copy into the
                # destination directory first, then atomically rename on that drive.
                local_tmp = backup_dir / (final.name + ".tmp")
                try:
                    shutil.copy2(encrypted, local_tmp)
                    os.replace(local_tmp, final)
                finally:
                    if local_tmp.exists():
                        local_tmp.unlink()

            offsite_value = os.environ.get("BACKUP_OFFSITE_DIR", "").strip()
            if offsite_value:
                offsite_dir = Path(offsite_value).resolve()
                if offsite_dir != backup_dir:
                    try:
                        offsite_dir.mkdir(parents=True, exist_ok=True)
                        offsite_tmp = offsite_dir / (final.name + ".tmp")
                        shutil.copy2(final, offsite_tmp)
                        os.replace(offsite_tmp, offsite_dir / final.name)
                    except OSError as exc:
                        raise CommandError(f"پشتیبان محلی ساخته شد اما کپی در مسیر دوم ناموفق بود: {exc}") from exc

            cutoff = datetime.now().timestamp() - days * 86400
            folders = [backup_dir] + ([offsite_dir] if offsite_value and offsite_dir != backup_dir else [])
            for folder in folders:
                for old in folder.glob("UniversityPurchase_*.upbk"):
                    try:
                        if old.stat().st_mtime < cutoff:
                            old.unlink()
                    except OSError as exc:
                        self.stderr.write(f"حذف نسخه قدیمی ناموفق بود: {old.name}: {exc}")

            self.stdout.write(self.style.SUCCESS(f"پشتیبان رمزگذاری‌شده ساخته شد: {final}"))
        except subprocess.CalledProcessError as exc:
            raise CommandError(f"اجرای pg_dump ناموفق بود: {(exc.stderr or '')[-1500:]}") from exc
        except (OSError, tarfile.TarError, zipfile.BadZipFile) as exc:
            raise CommandError(f"تهیه پشتیبان ناموفق بود: {exc}") from exc
