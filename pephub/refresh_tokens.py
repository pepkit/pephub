import hashlib
import secrets
import threading
import time
from typing import Optional

REFRESH_TOKEN_TTL = (
    60 * 24 * 60 * 60
)  # 60 days from sign-in; rotation does not extend it

# Jobs that share one sign-in can refresh at the same moment. A used token is
# still exchanged for this many seconds, so the slower job is not signed out.
REUSE_GRACE = 30


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class RefreshTokenStore:
    """
    Server-side store of device-login refresh tokens, in process memory (lost
    on restart, like every PEPhub sign-in). Only SHA-256 hashes are kept.
    Tokens rotate on use; presenting a token used more than ``grace`` seconds
    ago revokes the whole family (a leaked-token signal). A family ends ``ttl``
    seconds after sign-in however often it is used, so the org list in its
    claims is never older than that.
    """

    def __init__(self, ttl: int = REFRESH_TOKEN_TTL, grace: int = REUSE_GRACE):
        self._ttl = ttl
        self._grace = grace
        self._lock = threading.Lock()
        self._records = {}  # hash -> dict(family, login, claims, expires, used_at)

    def _new(self, family: str, login: str, claims: dict, expires: float) -> str:
        token = secrets.token_urlsafe(48)
        self._records[_hash(token)] = {
            "family": family,
            "login": login,
            "claims": claims,
            "expires": expires,
            "used_at": None,
        }
        return token

    def issue(self, claims: dict) -> str:
        """Start a new family for a freshly authenticated user."""
        with self._lock:
            self._purge()
            return self._new(
                secrets.token_hex(8), claims["login"], claims, time.time() + self._ttl
            )

    def rotate(self, token: str) -> Optional[tuple]:
        """
        Exchange a refresh token. Returns (claims, new_refresh_token), or None
        if the token is unknown, expired, revoked, or used before the grace period.
        """
        with self._lock:
            rec = self._records.get(_hash(token))
            if rec is None:
                return None
            now = time.time()
            if rec["used_at"] is not None and now - rec["used_at"] > self._grace:
                self._drop_family(rec["family"])
                return None
            if rec["expires"] < now:
                return None
            if rec["used_at"] is None:
                rec["used_at"] = now
            new = self._new(rec["family"], rec["login"], rec["claims"], rec["expires"])
            return rec["claims"], new

    def revoke(self, token: str) -> bool:
        with self._lock:
            rec = self._records.get(_hash(token))
            if rec is None:
                return False
            self._drop_family(rec["family"])
            return True

    def revoke_login(self, login: str) -> int:
        with self._lock:
            hashes = [h for h, r in self._records.items() if r["login"] == login]
            for h in hashes:
                del self._records[h]
            return len(hashes)

    def _drop_family(self, family: str):
        for h in [h for h, r in self._records.items() if r["family"] == family]:
            del self._records[h]

    def _purge(self):
        now = time.time()
        for h in [h for h, r in self._records.items() if r["expires"] < now]:
            del self._records[h]


refresh_store = RefreshTokenStore()
