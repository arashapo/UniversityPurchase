"""Superuser-only browser interface API for encrypted backup management."""
import json
import os
import re
import tempfile
import uuid
import zipfile
from datetime import datetime
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.core.management import call_command, CommandError
from django.db import connections
from django.utils import timezone
from cryptography.exceptions import InvalidTag
from rest_framework.permissions import BasePermission
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from .audit import log_action
from .backup_crypto import decrypt_file, load_backup_key
from .maintenance_middleware import begin_maintenance, end_maintenance


class IsActiveSuperuser(BasePermission):
    message = "فقط مدیر اصلی سامانه اجازه انجام این عملیات را دارد."

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and user.is_superuser
            and not user.manually_locked
            and not user.is_login_locked()
            and not user.must_change_password
        )


def _backup_roots():
    configured = os.environ.get("BACKUP_DIR", "").strip()
    primary = Path(configured).expanduser() if configured else Path(settings.BASE_DIR) / "backups_data"
    roots = [("local", primary.resolve())]
    offsite = os.environ.get("BACKUP_OFFSITE_DIR", "").strip()
    if offsite:
        secondary = Path(offsite).expanduser().resolve()
        if secondary != roots[0][1]:
            roots.append(("secondary", secondary))
    return roots


def _max_upload_bytes():
    try:
        return max(1, int(os.environ.get("BACKUP_UPLOAD_MAX_BYTES", str(20 * 1024**3))))
    except (TypeError, ValueError):
        return 20 * 1024**3


def _inspect_backup(path):
    """Authenticate and inspect the encrypted container without touching live data."""
    key = load_backup_key()
    with tempfile.TemporaryDirectory(prefix="upbk-check-", dir=str(path.parent)) as temp:
        decrypted = Path(temp) / "container.zip"
        decrypt_file(path, decrypted, key)
        with zipfile.ZipFile(decrypted, "r") as archive:
            names = archive.namelist()
            required = {"database.dump", "media.tar.gz", "manifest.json"}
            if len(names) != len(set(names)) or not required.issubset(set(names)):
                raise ValueError("ساختار فایل پشتیبان کامل یا معتبر نیست.")
            for name in required:
                if archive.getinfo(name).file_size > 20 * 1024**3:
                    raise ValueError("اندازه یکی از اجزای پشتیبان بیش از حد مجاز است.")
            if archive.getinfo("manifest.json").file_size > 1024 * 1024:
                raise ValueError("اطلاعات شناسنامه پشتیبان غیرمجاز است.")
            manifest = json.loads(archive.read("manifest.json"))
            if not isinstance(manifest, dict):
                raise ValueError("شناسنامه پشتیبان ساختار معتبری ندارد.")
            database_name = str(settings.DATABASES["default"]["NAME"])
            if manifest.get("format") != 1 or manifest.get("database") != database_name:
                raise ValueError("این پشتیبان متعلق به پایگاه داده تنظیم‌شده نیست.")
            created_at = str(manifest.get("created_at") or "")
    return {"created_at": created_at, "database": str(settings.DATABASES["default"]["NAME"])}


def _entry(path, source):
    stat = path.stat()
    return {
        "name": path.name,
        "source": source,
        "size_bytes": stat.st_size,
        "modified_at": datetime.fromtimestamp(stat.st_mtime).astimezone().isoformat(),
    }


def _find_backup(name, source):
    roots = dict(_backup_roots())
    if source not in roots or not name or Path(name).name != name or not name.lower().endswith(".upbk"):
        return None
    root = roots[source]
    candidate = (root / name).resolve()
    if not candidate.is_relative_to(root) or not candidate.is_file():
        return None
    return candidate


class BackupListView(APIView):
    permission_classes = [IsActiveSuperuser]

    def get(self, request):
        rows = []
        for source, root in _backup_roots():
            if not root.is_dir():
                continue
            try:
                for path in root.glob("*.upbk"):
                    if path.is_file():
                        rows.append(_entry(path, source))
            except OSError:
                continue
        rows.sort(key=lambda item: item["modified_at"], reverse=True)
        return Response({"backups": rows, "upload_limit_bytes": _max_upload_bytes()})


class BackupCreateView(APIView):
    permission_classes = [IsActiveSuperuser]

    def post(self, request):
        output = StringIO()
        try:
            call_command("backup_db", stdout=output, stderr=output)
        except (CommandError, OSError, ValueError) as exc:
            return Response({"detail": str(exc)}, status=400)
        log_action(request.user, "backup_created", "تهیه پشتیبان از پنل مدیر اصلی", request)
        return Response({"detail": "پشتیبان‌گیری با موفقیت انجام شد.", "output": output.getvalue()})


class BackupUploadView(APIView):
    permission_classes = [IsActiveSuperuser]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        uploaded = request.FILES.get("backup_file")
        if not uploaded:
            return Response({"detail": "فایل پشتیبان را انتخاب کنید."}, status=400)
        if not uploaded.name.lower().endswith(".upbk"):
            return Response({"detail": "فقط فایل‌های رمزگذاری‌شده با پسوند .upbk پذیرفته می‌شوند."}, status=400)
        if uploaded.size <= 0 or uploaded.size > _max_upload_bytes():
            return Response({"detail": "حجم فایل خالی یا بیشتر از سقف مجاز بارگذاری است."}, status=413)

        roots = dict(_backup_roots())
        root = roots["local"]
        try:
            root.mkdir(parents=True, exist_ok=True)
            original = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(uploaded.name).name).strip("._")
            if not original.lower().endswith(".upbk"):
                original = "backup.upbk"
            original = original[-100:]
            stored_name = f"Upload_{timezone.localtime():%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:8]}_{original}"
            destination = (root / stored_name).resolve()
            if not destination.is_relative_to(root):
                return Response({"detail": "نام فایل نامعتبر است."}, status=400)
            with destination.open("wb") as target:
                for chunk in uploaded.chunks():
                    target.write(chunk)
            details = _inspect_backup(destination)
        except (OSError, ValueError, zipfile.BadZipFile, json.JSONDecodeError, InvalidTag, RuntimeError) as exc:
            try:
                destination.unlink(missing_ok=True)
            except (OSError, UnboundLocalError):
                pass
            return Response({"detail": f"فایل پشتیبان تأیید نشد: {exc}"}, status=400)

        log_action(request.user, "backup_uploaded", f"بارگذاری پشتیبان {stored_name}", request)
        return Response({
            "detail": "فایل بارگذاری و اعتبار رمزگذاری و مشخصات آن بررسی شد.",
            "backup": _entry(destination, "local"),
            "created_at": details["created_at"],
        }, status=201)


class BackupRestoreView(APIView):
    permission_classes = [IsActiveSuperuser]

    def post(self, request):
        name = str(request.data.get("name") or "")
        source = str(request.data.get("source") or "local")
        if request.data.get("confirmation") != "بازیابی":
            return Response({"detail": "برای تأیید نهایی، عبارت «بازیابی» را وارد کنید."}, status=400)
        candidate = _find_backup(name, source)
        if candidate is None:
            return Response({"detail": "فایل پشتیبان انتخاب‌شده پیدا نشد."}, status=404)
        try:
            _inspect_backup(candidate)
        except (OSError, ValueError, zipfile.BadZipFile, json.JSONDecodeError) as exc:
            return Response({"detail": f"فایل پشتیبان قابل بازیابی نیست: {exc}"}, status=400)

        try:
            begin_maintenance(timeout=120)
        except (RuntimeError, TimeoutError) as exc:
            return Response({"detail": str(exc)}, status=503)

        try:
            # Wait for in-flight web requests to finish before closing connections.
            connections.close_all()
            output = StringIO()
            call_command("restore_backup", str(candidate), confirm=True, stdout=output, stderr=output)
            connections.close_all()
            log_action(None, "backup_restored", f"بازیابی از فایل {candidate.name}", request)
            return Response({"detail": "بازیابی پایگاه داده و فایل‌های پیوست انجام شد. سامانه دوباره در دسترس است."})
        except (CommandError, OSError, ValueError) as exc:
            try:
                log_action(None, "backup_restore_failed", f"{candidate.name}: {exc}", request)
            except Exception:
                pass
            return Response({"detail": f"بازیابی انجام نشد: {exc}"}, status=400)
        finally:
            connections.close_all()
            end_maintenance()
