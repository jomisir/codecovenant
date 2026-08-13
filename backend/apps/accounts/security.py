"""Login-failure accounting and the automatic IP block that follows from it."""

from __future__ import annotations

import logging
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from apps.security.audit import record
from apps.security.middleware import invalidate_security_caches
from apps.security.models import AuditAction, BlockReason, IPBlock

from .models import LoginAttempt

logger = logging.getLogger("jebena.security")


def register_login_failure(request, email: str, reason: str, user=None) -> None:
    """
    Record a failed attempt and block the source address once it crosses the
    threshold inside the window.

    The block is on the address, not the account: locking the account would let
    anyone lock out any user they can name, which is a denial-of-service handed
    to the attacker.
    """
    ip = getattr(request, "client_ip", None)
    LoginAttempt.objects.create(
        email=email,
        user=user,
        succeeded=False,
        failure_reason=reason[:80],
        ip_address=ip,
        ip_country=getattr(request, "ip_country", "") or "",
        user_agent=(request.META.get("HTTP_USER_AGENT", "") if request else "")[:400],
    )
    record(
        AuditAction.LOGIN_FAILED,
        request=request,
        actor=user,
        subject_type="User",
        subject_id=str(user.pk) if user else "",
        metadata={"email": email, "reason": reason},
    )

    if not ip:
        return

    window = timedelta(minutes=settings.LOGIN_FAILURE_WINDOW_MINUTES)
    since = timezone.now() - window
    failures = LoginAttempt.objects.filter(
        ip_address=ip, succeeded=False, created_at__gte=since
    ).count()

    if failures < settings.LOGIN_FAILURE_BLOCK_THRESHOLD:
        return

    already = any(
        block.is_live and block.contains(ip)
        for block in IPBlock.objects.filter(reason=BlockReason.FAILED_LOGINS)
    )
    if already:
        return

    cidr = f"{ip}/32" if ":" not in ip else f"{ip}/128"
    block = IPBlock.objects.create(
        cidr=cidr,
        reason=BlockReason.FAILED_LOGINS,
        detail=f"{failures} failed sign-ins in {settings.LOGIN_FAILURE_WINDOW_MINUTES} minutes",
        is_automatic=True,
        expires_at=timezone.now() + timedelta(minutes=settings.LOGIN_FAILURE_BLOCK_MINUTES),
    )
    invalidate_security_caches()
    record(
        AuditAction.IP_BLOCKED,
        request=request,
        subject=block,
        metadata={"cidr": cidr, "failures": failures, "automatic": True},
    )
    logger.warning("auto-blocked ip=%s after %s failures", ip, failures)
