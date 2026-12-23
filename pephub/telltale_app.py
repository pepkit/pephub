"""Telltale wiring for PEPhub: the one ``tt`` instance and its hooks.

Telltale (copied into ``pephub/_vendor/telltale`` by telltale's
``scripts/vendor.sh``, never edited here) records how the API is used: errors,
dead ends, slow requests, which client called (web UI, pephubclient, agents),
and the notes people send with the Send feedback button. It never changes a
response.

**Every TELLTALE_* setting is read when this module is imported.**
``pephub/main.py`` imports it above ``clear_environment()``, which deletes the
whole process environment so that an uploaded PEP cannot read a secret through
``$VARIABLES``. A setting read after that call comes back empty, so nothing
here may read ``os.environ`` lazily. ``tests/test_telltale.py`` checks this.

Two choices keep production free of telltale secrets:

- ``TELLTALE_DB_URL=app`` means PEPhub's own Postgres (the ``POSTGRES_*``
  settings). Telltale keeps its tables in their own ``telltale`` schema there
  and creates them itself at start-up, so there is no migration to run.
- Without ``TELLTALE_SECRET``, the secret that hashes user ids is derived from
  ``GH_CLIENT_SECRET``, so the same login hashes the same way across restarts.
  (``JWT_SECRET`` is random per process in production, so it cannot be used.)

PEPhub has sign-in, so intake stays closed: only a signed-in caller may send
feedback or a browser error report. A contact typed by a signed-out sender is
dropped (``anon_contact``), and the web form does not ask for one.

The lab portal at https://lab.databio.org reads the recorded data, either with
the key in ``TELLTALE_ADMIN_KEY`` or with calls it signs
(``TELLTALE_PORTAL_ISSUER``). GitHub logins in ``TELLTALE_ADMINS`` may read it
with their own PEPhub sign-in.
"""

import hashlib
import hmac
import os
from typing import Optional

import jwt
from sqlalchemy.engine import URL

from ._vendor.telltale import Config, Telltale
from ._vendor.telltale.classify import ClientInfo
from .const import (
    DEFAULT_POSTGRES_DB,
    DEFAULT_POSTGRES_HOST,
    DEFAULT_POSTGRES_PASSWORD,
    DEFAULT_POSTGRES_PORT,
    DEFAULT_POSTGRES_USER,
    JWT_SECRET,
    PKG_NAME,
)

#: The lab portal, which reads the recorded data. It signs its calls, so it
#: needs no key stored here. ``TELLTALE_PORTAL_ISSUER`` is PEPhub's name for
#: telltale's own ``TELLTALE_TRUSTED_ISSUER``; either sets it.
PORTAL_ISSUER_VAR = "TELLTALE_PORTAL_ISSUER"

#: Never put a project name in a record: a 404 message quotes "ns/name:tag"
#: and 'ns/name', and a private project's name is private.
SCRUB_PATTERNS = (
    r"[\w.-]+/[\w.-]+:[\w.-]+",  # registry path ns/name:tag
    r"'[\w.-]+/[\w.-]+'",  # 'ns/name'
)

#: Detail keys PEPhub sends beyond telltale's own allowlist; others are dropped.
DETAIL_KEYS = ("error_count",)


def _postgres_url() -> str:
    """PEPhub's own database, from the settings pepdbagent uses."""
    return URL.create(
        "postgresql",
        username=os.environ.get("POSTGRES_USER") or DEFAULT_POSTGRES_USER,
        password=os.environ.get("POSTGRES_PASSWORD") or DEFAULT_POSTGRES_PASSWORD,
        host=os.environ.get("POSTGRES_HOST") or DEFAULT_POSTGRES_HOST,
        port=int(os.environ.get("POSTGRES_PORT") or DEFAULT_POSTGRES_PORT),
        database=os.environ.get("POSTGRES_DB") or DEFAULT_POSTGRES_DB,
    ).render_as_string(hide_password=False)


def _config() -> Config:
    """Every telltale setting, read from the environment once, at import."""
    cfg = Config.from_env(app=PKG_NAME, api_prefix="/api/v1")
    if cfg.db_url == "app":
        cfg.db_url = _postgres_url()
    gh_secret = os.environ.get("GH_CLIENT_SECRET", "")
    if not os.environ.get("TELLTALE_SECRET") and gh_secret:
        cfg.secret = hmac.new(
            gh_secret.encode(), b"telltale-actor", hashlib.sha256
        ).hexdigest()
    portal = os.environ.get(PORTAL_ISSUER_VAR, "").strip()
    if portal:
        cfg.trusted_issuer = portal
    if not os.environ.get("TELLTALE_ANON_CONTACT"):
        # The form never asks a signed-out sender for a contact; drop one sent anyway.
        cfg.anon_contact = False
    cfg.extra_scrub_patterns = tuple(cfg.extra_scrub_patterns) + SCRUB_PATTERNS
    cfg.extra_detail_keys = tuple(cfg.extra_detail_keys) + DETAIL_KEYS
    return cfg


#: Built at import, so the settings are read before ``clear_environment()``.
#: Off, and every call below a no-op, without ``TELLTALE_DB_URL``.
tt = Telltale(_config())

#: GitHub logins that may read the telltale API with their PEPhub sign-in,
#: comma separated and case-insensitive. Empty means nobody.
ADMINS = frozenset(
    x.strip().lower()
    for x in os.environ.get("TELLTALE_ADMINS", "").split(",")
    if x.strip()
)


def _session(request) -> dict:
    """This request's PEPhub token claims, or ``{}``.

    Telltale's routes run outside ``access.admit``, so the token is decoded
    here. Never raises and never logs: a bad token is simply nobody.
    """
    header = request.headers.get("authorization") or ""
    token = header[7:] if header[:7].lower() == "bearer " else header
    token = token.strip()
    if not token:
        return {}
    try:
        claims = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
    except Exception:
        return {}
    return claims if isinstance(claims, dict) else {}


def classify(request) -> Optional[ClientInfo]:
    """Name the client. Runs before sign-in, on headers only.

    pephubclient sends its token with no ``Bearer`` prefix, which nothing else
    does. The web UI sends ``X-Telltale-Client``, which telltale reads itself.
    """
    auth = request.headers.get("authorization", "")
    if auth and not auth.lower().startswith("bearer "):
        return ClientInfo("own_client", "pephubclient")
    return None


def actor(request) -> Optional[str]:
    """The signed-in GitHub login, or None. Telltale hashes it before storing."""
    login = _session(request).get("login")
    return login.lower() if isinstance(login, str) and login else None


def sender(request) -> Optional[str]:
    """Who sent a feedback note, for a signed-in user only: the GitHub login,
    plus the name and email when the token carries them."""
    claims = _session(request)
    login = claims.get("login")
    if not isinstance(login, str) or not login:
        return None
    name, email = claims.get("name"), claims.get("email")
    extra = " ".join(
        part
        for part in (name, f"<{email}>" if email else None)
        if isinstance(part, str) and part
    )
    return f"{login.lower()} ({extra})" if extra else login.lower()


def authorize(request) -> Optional[str]:
    """The app's own sign-in for the telltale API: a PEPhub token whose GitHub
    login is in ``TELLTALE_ADMINS`` gets full access. Nobody gets read-only."""
    if not ADMINS:
        return None
    login = _session(request).get("login")
    return "admin" if isinstance(login, str) and login.lower() in ADMINS else None


tt.classify_hook = classify
tt.actor_hook = actor
tt.sender_hook = sender
tt.authorize = authorize


def install(app) -> None:
    """Add telltale to ``app``. A no-op when telltale is off."""
    tt.install(app)


def server_error(exc: Exception, where: str) -> None:
    """Record an exception a handler is about to hide behind a 4xx answer.

    Changes no response and never raises. ``where`` names the handler, so one
    code does not merge unrelated failures.
    """
    tt.event(
        kind="server_error",
        code=f"exception:{type(exc).__name__}",
        detail={"exception_type": type(exc).__name__, "top_frame": where},
    )


def dead_end(code: str, detail: Optional[dict] = None) -> None:
    """Record a request that worked but went nowhere, such as an empty search.
    Changes no response and never raises."""
    tt.dead_end(code, detail=detail)
