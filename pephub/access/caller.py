"""Who is calling: a signed-in user or an anonymous caller.

Resolved once per request by ``admit`` and kept on ``request.state.caller``.
``Authorization`` holds a PEPhub token, with or without ``Bearer``; without
it the caller is anonymous.

A revoked token is always 401. An expired token, or one PEPhub did not issue,
follows ``PEPHUB_LIMITS_MODE``: 401 ``invalid_token`` in ``enforce``; in
``report`` it is logged and the caller is anonymous, as before limits; in
``off`` the caller is anonymous.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

import jwt
from fastapi import HTTPException, Request

from ..const import JWT_SECRET, PKG_NAME
from ..developer_keys import dev_key_handler
from .ratelimit import bucket_tag, client_ip, ip_key
from .settings import get_settings

_LOGGER = logging.getLogger(PKG_NAME)


@dataclass(frozen=True)
class Caller:
    kind: str  # "user" | "anonymous"
    ip: str
    session: Optional[dict]  # decoded PEPhub JWT claims, or None


def api_error(
    status: int, code: str, message: str, headers: Optional[dict] = None
) -> HTTPException:
    """An access error in the lab's shape: ``{"detail": {"error", "message"}}``."""
    return HTTPException(
        status_code=status,
        detail={"error": code, "message": message},
        headers=headers,
    )


def _invalid_token(message: str) -> HTTPException:
    return api_error(
        401,
        "invalid_token",
        message,
        headers={"WWW-Authenticate": 'Bearer error="invalid_token"'},
    )


def resolve_caller(request: Request) -> Caller:
    """Who is calling, or 401 for a token that does not check out."""
    ip = client_ip(request)
    auth = request.headers.get("authorization")
    if auth is None:
        return Caller("anonymous", ip, None)
    token = auth[7:] if auth[:7].lower() == "bearer " else auth
    token = token.strip()
    if token and dev_key_handler.is_key_bad(token[-5:]):
        raise _invalid_token("This token has been revoked.")
    try:
        return Caller("user", ip, jwt.decode(token, JWT_SECRET, algorithms=["HS256"]))
    except jwt.InvalidTokenError as e:
        mode = get_settings().mode
        if mode == "enforce":
            if isinstance(e, jwt.ExpiredSignatureError):
                raise _invalid_token("This token has expired. Sign in to PEPhub again.")
            raise _invalid_token(
                "This token was not issued by PEPhub, or is no longer valid. "
                "Sign in to PEPhub again, or send no token."
            )
        if mode == "report":
            _LOGGER.warning(
                f"limits report: would refuse kind=invalid_token "
                f"bucket={bucket_tag(ip_key(ip))} {request.method} {request.url.path}"
            )
        return Caller("anonymous", ip, None)


def caller_for(request: Request) -> Caller:
    """The caller ``admit`` stored for this request, resolving it if it did not run."""
    caller = getattr(request.state, "caller", None)
    if caller is None:
        caller = resolve_caller(request)
        request.state.caller = caller
    return caller
