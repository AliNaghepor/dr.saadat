import hashlib
import hmac
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.http import HttpRequest
from django.utils import timezone

from dr_saadat.apps.identity.models import LoginThrottle


def _policy() -> tuple[timedelta, timedelta, int, int]:
    """Read validated, deployment-configurable login abuse limits."""
    return (
        timedelta(seconds=settings.LOGIN_THROTTLE_WINDOW_SECONDS),
        timedelta(seconds=settings.LOGIN_THROTTLE_LOCKOUT_SECONDS),
        settings.LOGIN_THROTTLE_ACCOUNT_IP_MAX_ATTEMPTS,
        settings.LOGIN_THROTTLE_IP_MAX_ATTEMPTS,
    )


def _bucket_keys(request: HttpRequest, username: str) -> list[tuple[str, str, int]]:
    remote_ip = request.META.get("REMOTE_ADDR", "").strip() or "unknown"
    normalized_username = username.strip().casefold()
    secret = settings.SECRET_KEY.encode("utf-8")
    _, _, account_ip_limit, ip_limit = _policy()

    def digest(value: str) -> str:
        return hmac.new(secret, value.encode("utf-8"), hashlib.sha256).hexdigest()

    return [
        (
            LoginThrottle.BucketType.ACCOUNT_IP,
            digest(f"account-ip:{normalized_username}:{remote_ip}"),
            account_ip_limit,
        ),
        (
            LoginThrottle.BucketType.IP,
            digest(f"ip:{remote_ip}"),
            ip_limit,
        ),
    ]


def get_login_throttle_wait(request: HttpRequest, username: str) -> int | None:
    """Return seconds remaining when either hashed bucket is locked."""
    now = timezone.now()
    keys = _bucket_keys(request, username)
    locked_until_values = LoginThrottle.objects.filter(
        bucket_type__in=[item[0] for item in keys],
        bucket_hash__in=[item[1] for item in keys],
        locked_until__gt=now,
    ).values_list("locked_until", flat=True)
    waits = [
        max(1, int((locked_until - now).total_seconds()))
        for locked_until in locked_until_values
        if locked_until is not None
    ]
    return max(waits) if waits else None


def record_login_failure(request: HttpRequest, username: str) -> bool:
    """Increment buckets atomically; return true only when a bucket first locks."""
    window, lockout, _, _ = _policy()
    now = timezone.now()
    newly_locked = False
    with transaction.atomic():
        for bucket_type, bucket_hash, limit in _bucket_keys(request, username):
            bucket, _ = LoginThrottle.objects.select_for_update().get_or_create(
                bucket_type=bucket_type,
                bucket_hash=bucket_hash,
                defaults={"window_started_at": now},
            )
            if now - bucket.window_started_at >= window:
                bucket.failed_attempts = 0
                bucket.window_started_at = now
                bucket.locked_until = None
            bucket.failed_attempts += 1
            if bucket.failed_attempts >= limit and bucket.locked_until is None:
                bucket.locked_until = now + lockout
                newly_locked = True
            bucket.save(
                update_fields=[
                    "failed_attempts",
                    "window_started_at",
                    "locked_until",
                    "updated_at",
                ]
            )
    return newly_locked


def clear_login_throttle(request: HttpRequest, username: str) -> None:
    """Clear the successful account/IP and source-IP buckets."""
    keys = _bucket_keys(request, username)
    for bucket_type, bucket_hash, _ in keys:
        LoginThrottle.objects.filter(bucket_type=bucket_type, bucket_hash=bucket_hash).delete()
