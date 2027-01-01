"""Admission: one app-wide dependency that resolves the caller and applies limits.

- Calls are limited per minute and per day: anonymous callers per IP (IPv6
  per /64), signed-in callers per login.
- Search, the slowest call, also has a lower per-minute limit of its own.
- Sign-in routes also have strict per-IP limits of their own.

``PEPHUB_LIMITS_MODE``: ``off`` applies no limit; ``report`` logs each call
that would be refused and lets it through; ``enforce`` refuses it (429). The
sign-in limits apply in ``report`` too: they replace limits that were already
enforced.
"""

from __future__ import annotations

import logging

from fastapi import HTTPException, Request

from ..const import PKG_NAME
from .caller import Caller, api_error, resolve_caller
from .ratelimit import SlidingWindowLimiter, bucket_tag, ip_key
from .settings import get_settings

_LOGGER = logging.getLogger(PKG_NAME)

MINUTE = 60
DAY = 86400

#: Never limited and never need a caller. (The API reference and the OpenAPI
#: document do not run app-wide dependencies at all.)
EXEMPT = {
    "/",
    "/api/v1",
    "/api/v1/",
    "/api/v1/_version",
    "/api/v1/service-info",
    "/health/live",
    "/health/ready",
}

#: Telltale's own routes (pephub/telltale_app.py). They check who is calling
#: themselves, with their own keys, their own per-address lockout and their own
#: daily caps. A telltale key is not a PEPhub token, so resolve_caller would
#: refuse it. POST /api/v1/feedback is not here: it takes a PEPhub token and
#: counts against the general limits like any other call.
TELLTALE_PREFIX = "/api/v1/_telltale"

#: Per-IP limits per minute on sign-in routes, on top of the general limits.
AUTH_LIMITS = {
    ("POST", "/auth/user/keys"): 5,
    ("POST", "/auth/device/init"): 10,
    ("POST", "/auth/device/token"): 60,
    ("POST", "/auth/token/refresh"): 30,
    ("GET", "/auth/login"): 20,
    ("GET", "/auth/callback"): 20,
}

SEARCH_PREFIX = "/api/v1/search/"

MINUTE_LIMITER = SlidingWindowLimiter()
DAY_LIMITER = SlidingWindowLimiter()


def _refuse(caller: Caller, retry_after: int) -> HTTPException:
    if caller.kind == "anonymous":
        message = (
            "Too many requests from your address. Sign in to PEPhub for higher limits."
        )
    else:
        message = f"Too many requests. Try again in {retry_after} seconds."
    return api_error(
        429, "rate_limited", message, headers={"Retry-After": str(retry_after)}
    )


def _over(
    limiter: SlidingWindowLimiter,
    bucket: str,
    limit: int,
    window: int,
    caller: Caller,
    request: Request,
    enforce: bool,
    name: str,
) -> bool:
    """Count one call against one limit. Over the limit: 429 when enforcing,
    else log it and return True."""
    allowed, _, retry_after = limiter.hit(bucket, limit, window)
    if allowed:
        return False
    if enforce:
        raise _refuse(caller, retry_after)
    _LOGGER.warning(
        f"limits report: would refuse kind={caller.kind} bucket={bucket_tag(bucket)} "
        f"limit={name} {request.method} {request.url.path}"
    )
    return True


def admit(request: Request) -> None:
    """Resolve the caller and apply the limits for this request."""
    path = request.url.path
    if path in EXEMPT or path.startswith(TELLTALE_PREFIX):
        return
    caller = resolve_caller(request)
    request.state.caller = caller

    settings = get_settings()
    if settings.mode == "off":
        return
    enforce = settings.mode == "enforce"

    auth_limit = AUTH_LIMITS.get((request.method, path))
    if auth_limit is not None:
        bucket = f"auth:{request.method}:{path}:{ip_key(caller.ip)}"
        allowed, _, retry_after = MINUTE_LIMITER.hit(bucket, auth_limit, MINUTE)
        if not allowed:
            raise _refuse(caller, retry_after)

    login = (caller.session or {}).get("login")
    if caller.kind == "user" and login:
        bucket = f"user:{str(login).lower()}"
        per_minute, per_day = settings.user_per_minute, settings.user_per_day
        search_per_minute = settings.user_search_per_minute
    else:
        bucket = f"ip:{ip_key(caller.ip)}"
        per_minute, per_day = settings.anon_per_minute, settings.anon_per_day
        search_per_minute = settings.anon_search_per_minute

    if path.startswith(SEARCH_PREFIX) and _over(
        MINUTE_LIMITER,
        f"search:{bucket}",
        search_per_minute,
        MINUTE,
        caller,
        request,
        enforce,
        "search",
    ):
        return
    # A call over a minute limit is not counted against the day.
    if not _over(
        MINUTE_LIMITER, bucket, per_minute, MINUTE, caller, request, enforce, "minute"
    ):
        _over(DAY_LIMITER, bucket, per_day, DAY, caller, request, enforce, "day")
