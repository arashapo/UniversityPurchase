"""پایش سبک سامانه؛ داده‌ها حداکثر هر ۳۰ ثانیه یک‌بار محاسبه و cache می‌شوند."""
import os
import logging
import socket
import time
from pathlib import Path

import psutil
from django.conf import settings
from django.core.cache import cache
from django.db import connection
from django.db.models import Count, Q, Sum
from django.utils import timezone
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import AuditLog, User
from purchasing.models import PurchaseAttachment, PurchaseRequest


logger = logging.getLogger(__name__)


class IsSuperuserOnly(BasePermission):
    message = "فقط مدیر اصلی اجازه دسترسی به پایش سلامت سامانه را دارد."

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_active and user.is_superuser)


def _existing_path(path):
    candidate = Path(path)
    while not candidate.exists() and candidate != candidate.parent:
        candidate = candidate.parent
    return candidate


def _database_size():
    with connection.cursor() as cursor:
        if connection.vendor == "postgresql":
            cursor.execute("SELECT pg_database_size(current_database())")
            return int(cursor.fetchone()[0])
        if connection.vendor == "sqlite":
            cursor.execute("PRAGMA page_count")
            pages = int(cursor.fetchone()[0])
            cursor.execute("PRAGMA page_size")
            return pages * int(cursor.fetchone()[0])
    return None


def _build_snapshot():
    now = timezone.now()
    db_started = time.perf_counter()
    database = {"connected": False, "latency_ms": None, "size_bytes": None}
    users = {"total": None, "active": None, "online_5m": None}
    requests = {"total": None, "by_status": {}, "by_procurement_status": {}}
    storage = {"attachments_bytes": None}
    activity = {"failed_logins_24h": None}

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        database["connected"] = True
        database["latency_ms"] = round((time.perf_counter() - db_started) * 1000, 2)
        database["size_bytes"] = _database_size()

        user_counts = User.objects.aggregate(
            total=Count("id"),
            active=Count("id", filter=Q(is_active=True)),
            online=Count("id", filter=Q(is_active=True, last_seen__gte=now - timezone.timedelta(minutes=5))),
        )
        users = {
            "total": user_counts["total"],
            "active": user_counts["active"],
            "online_5m": user_counts["online"],
        }

        status_rows = list(PurchaseRequest.objects.values("status").annotate(total=Count("id")))
        procurement_rows = list(
            PurchaseRequest.objects.exclude(procurement_status="")
            .values("procurement_status").annotate(total=Count("id"))
        )
        requests = {
            "total": sum(row["total"] for row in status_rows),
            "by_status": {row["status"]: row["total"] for row in status_rows},
            "by_procurement_status": {
                row["procurement_status"]: row["total"] for row in procurement_rows
            },
        }
        storage["attachments_bytes"] = int(
            PurchaseAttachment.objects.aggregate(total=Sum("size"))["total"] or 0
        )
        activity["failed_logins_24h"] = AuditLog.objects.filter(
            action="login_failed", created_at__gte=now - timezone.timedelta(hours=24)
        ).count()
    except Exception:
        # جزئیات فنی فقط در گزارش سرور ثبت می‌شود، نه در پاسخ مرورگر.
        logger.exception("System monitoring database snapshot failed")
        database["connected"] = False

    process = psutil.Process(os.getpid())
    virtual_memory = psutil.virtual_memory()
    disk = psutil.disk_usage(str(_existing_path(settings.MEDIA_ROOT)))
    net = psutil.net_io_counters()
    interfaces = psutil.net_if_stats()
    server = {
        "hostname": socket.gethostname(),
        "platform": os.name,
        "cpu_percent": psutil.cpu_percent(interval=None),
        "memory_percent": virtual_memory.percent,
        "memory_used_bytes": virtual_memory.used,
        "memory_total_bytes": virtual_memory.total,
        "process_memory_bytes": process.memory_info().rss,
        "process_uptime_seconds": max(0, int(time.time() - process.create_time())),
        "disk_total_bytes": disk.total,
        "disk_free_bytes": disk.free,
    }
    network = {
        "interfaces_up": sum(1 for item in interfaces.values() if item.isup),
        "interfaces_total": len(interfaces),
        "bytes_sent": net.bytes_sent if net else None,
        "bytes_received": net.bytes_recv if net else None,
    }
    return {
        "generated_at": now.isoformat(),
        "database": database,
        "server": server,
        "network": network,
        "users": users,
        "requests": requests,
        "storage": storage,
        "activity": activity,
    }


class SystemMonitoringView(APIView):
    permission_classes = [IsAuthenticated, IsSuperuserOnly]

    def get(self, request):
        started = time.perf_counter()
        snapshot = cache.get("system_monitor_snapshot_v1")
        if snapshot is None:
            snapshot = _build_snapshot()
            if snapshot["database"]["connected"]:
                cache.set("system_monitor_snapshot_v1", snapshot, 30)
        data = dict(snapshot)
        data["response_time_ms"] = round((time.perf_counter() - started) * 1000, 2)
        data["overall_status"] = (
            "healthy" if data["database"]["connected"] else "degraded"
        )
        return Response(data)
