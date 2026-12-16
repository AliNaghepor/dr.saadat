"""Host archive inventory. Never expose paths, keys or archive contents."""

from datetime import UTC, datetime
from pathlib import Path

from django.conf import settings
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.backup.services import BACKUP_SUFFIX


class BackupStatusSerializer(serializers.Serializer):
    available = serializers.BooleanField()
    count = serializers.IntegerField(allow_null=True)
    latest_modified = serializers.DateTimeField(allow_null=True)
    age_seconds = serializers.IntegerField(allow_null=True)
    freshness = serializers.ChoiceField(
        choices=["unknown", "missing", "recent", "stale", "clock_mismatch"]
    )


class BackupStatusView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=BackupStatusSerializer)
    def get(self, request: Request) -> Response:
        if not request.user.has_perm("settings.manage"):
            raise PermissionDenied("مشاهده وضعیت پشتیبان نیازمند مجوز تنظیمات است.")
        root = Path(settings.BACKUP_STORAGE_ROOT)
        try:
            if root.is_symlink() or not root.is_dir():
                raise OSError
            dates = [
                item.stat().st_mtime
                for item in root.iterdir()
                if item.suffix == BACKUP_SUFFIX and not item.is_symlink() and item.is_file()
            ]
        except OSError:
            return Response(
                {
                    "available": False,
                    "count": None,
                    "latest_modified": None,
                    "age_seconds": None,
                    "freshness": "unknown",
                },
                headers={"Cache-Control": "private, no-store"},
            )
        latest = max(dates) if dates else None
        elapsed = (datetime.now(UTC).timestamp() - latest) if latest is not None else None
        freshness = (
            "missing"
            if elapsed is None
            else ("clock_mismatch" if elapsed < 0 else "stale" if elapsed >= 86400 else "recent")
        )
        return Response(
            {
                "available": True,
                "count": len(dates),
                "latest_modified": datetime.fromtimestamp(latest, UTC)
                if latest is not None
                else None,
                "age_seconds": int(elapsed) if elapsed is not None and elapsed >= 0 else None,
                "freshness": freshness,
            },
            headers={"Cache-Control": "private, no-store"},
        )
