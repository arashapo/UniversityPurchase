import json
import os
import shutil
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path,PurePosixPath,PureWindowsPath

from django.conf import settings
from django.core.management.base import BaseCommand,CommandError
from accounts.backup_crypto import decrypt_file,load_backup_key
from accounts.management.commands.backup_db import _database_env,_pg_tool


def _extract_media(tar_path,destination):
    destination.mkdir(parents=True,exist_ok=True)
    with tarfile.open(tar_path,"r:gz") as archive:
        for member in archive.getmembers():
            name=PurePosixPath(member.name)
            windows_name=PureWindowsPath(member.name)
            if (
                name.is_absolute()
                or windows_name.is_absolute()
                or windows_name.drive
                or "\\" in member.name
                or ".." in name.parts
                or any(":" in part for part in name.parts)
                or not name.parts
                or name.parts[0]!="media"
            ):
                raise CommandError("مسیر نامعتبر در آرشیو رسانه وجود دارد.")
            if member.issym() or member.islnk() or not (member.isdir() or member.isfile()):
                raise CommandError("نوع فایل غیرمجاز در آرشیو رسانه وجود دارد.")
            relative=PurePosixPath(*name.parts[1:])
            if not relative.parts: continue
            target=destination.joinpath(*relative.parts)
            if not target.resolve().is_relative_to(destination.resolve()):
                raise CommandError("مسیر فایل از پوشه رسانه خارج می‌شود.")
            target.parent.mkdir(parents=True,exist_ok=True)
            if member.isdir(): target.mkdir(parents=True,exist_ok=True)
            else:
                source=archive.extractfile(member)
                if source is None: raise CommandError("خواندن فایل رسانه‌ای ناموفق بود.")
                with source,target.open("wb") as output: shutil.copyfileobj(source,output)


class Command(BaseCommand):
    help="بازیابی پایگاه داده و فایل‌های رسانه‌ای از پشتیبان رمزگذاری‌شده"

    def add_arguments(self,parser):
        parser.add_argument("backup_file")
        parser.add_argument("--confirm",action="store_true")

    def handle(self,*args,**options):
        if not options["confirm"]:
            raise CommandError("بازیابی داده‌های فعلی را جایگزین می‌کند؛ برای ادامه --confirm را وارد کنید.")
        roots=[Path(os.environ.get("BACKUP_DIR",settings.BASE_DIR/"backups_data")).resolve()]
        offsite=os.environ.get("BACKUP_OFFSITE_DIR","").strip()
        if offsite:
            offsite_root=Path(offsite).resolve()
            if offsite_root not in roots: roots.append(offsite_root)
        candidate=Path(options["backup_file"])
        if not candidate.is_absolute():
            matches=[(root/candidate).resolve() for root in roots if (root/candidate).is_file()]
            candidate=matches[0] if matches else (roots[0]/candidate).resolve()
        else:
            candidate=candidate.resolve()
        if not any(candidate.is_relative_to(root) for root in roots):
            raise CommandError("فایل بازیابی باید داخل BACKUP_DIR یا BACKUP_OFFSITE_DIR باشد.")
        if not candidate.is_file() or candidate.suffix.lower()!=".upbk":
            raise CommandError("فایل پشتیبان معتبر پیدا نشد.")
        try: key=load_backup_key()
        except ValueError as exc: raise CommandError(str(exc)) from exc
        media_root=Path(settings.MEDIA_ROOT).resolve()
        media_root.parent.mkdir(parents=True,exist_ok=True)
        try:
            with tempfile.TemporaryDirectory(prefix="universitypurchase-restore-",dir=media_root.parent) as temp:
                temp=Path(temp); zip_path=temp/"backup.zip"; dump=temp/"database.dump"
                media_tar=temp/"media.tar.gz"; staged=temp/"media_new"
                db=settings.DATABASES["default"]
                try:
                    decrypt_file(candidate,zip_path,key)
                    with zipfile.ZipFile(zip_path,"r") as z:
                        required={"database.dump","media.tar.gz","manifest.json"}
                        if not required.issubset(set(z.namelist())): raise CommandError("محتوای پشتیبان کامل نیست.")
                        for name in required:
                            if z.getinfo(name).file_size>20*1024*1024*1024: raise CommandError("اندازه فایل پشتیبان غیرمجاز است.")
                        manifest=json.loads(z.read("manifest.json"))
                        if manifest.get("format")!=1 or manifest.get("database")!=str(db["NAME"]):
                            raise CommandError("این نسخه پشتیبان متعلق به پایگاه دادهٔ تنظیم‌شده نیست.")
                        with z.open("database.dump") as src,dump.open("wb") as dst: shutil.copyfileobj(src,dst)
                        with z.open("media.tar.gz") as src,media_tar.open("wb") as dst: shutil.copyfileobj(src,dst)
                except (ValueError,zipfile.BadZipFile,KeyError,json.JSONDecodeError) as exc:
                    raise CommandError(f"فایل پشتیبان معتبر نیست: {exc}") from exc
                _extract_media(media_tar,staged)
                cmd=[_pg_tool("pg_restore"),"--exit-on-error","--single-transaction","--clean","--if-exists",
                     "--no-owner","--no-privileges","--host",str(db.get("HOST") or "localhost"),
                     "--port",str(db.get("PORT") or "5432"),"--username",str(db.get("USER") or ""),
                     "--dbname",str(db["NAME"]),str(dump)]
                old=temp/"media_old"; had_old=media_root.exists()
                if had_old: os.replace(media_root,old)
                try:
                    os.replace(staged,media_root)
                    subprocess.run(cmd,env=_database_env(),check=True,capture_output=True,text=True)
                except subprocess.CalledProcessError as exc:
                    shutil.rmtree(media_root,ignore_errors=True)
                    if had_old and old.exists(): os.replace(old,media_root)
                    raise CommandError(f"بازیابی دیتابیس ناموفق بود: {(exc.stderr or '')[-2000:]}") from exc
                except OSError:
                    if media_root.exists(): shutil.rmtree(media_root,ignore_errors=True)
                    if had_old and old.exists(): os.replace(old,media_root)
                    raise
            self.stdout.write(self.style.SUCCESS("بازیابی پایگاه داده و فایل‌های رسانه‌ای انجام شد."))
        except (OSError,tarfile.TarError,zipfile.BadZipFile) as exc:
            raise CommandError(f"بازیابی ناموفق بود: {exc}") from exc
