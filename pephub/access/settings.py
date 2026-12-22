"""Settings for API limits, read from the environment once.

The table of settings is in docs/developer/server-settings.md.
"""

import os
from dataclasses import dataclass
from functools import lru_cache

MODES = ("off", "report", "enforce")


@dataclass(frozen=True)
class AccessSettings:
    mode: str
    client_ip_header: str
    anon_per_minute: int
    anon_per_day: int
    user_per_minute: int
    user_per_day: int
    anon_search_per_minute: int
    user_search_per_minute: int


def _int(name: str, default: int) -> int:
    raw = (os.getenv(name) or "").strip()
    if not raw:
        return default
    if not raw.isdigit() or int(raw) < 1:
        raise RuntimeError(f"{name} must be a whole number above 0, not {raw!r}")
    return int(raw)


@lru_cache(maxsize=1)
def get_settings() -> AccessSettings:
    mode = (os.getenv("PEPHUB_LIMITS_MODE") or "enforce").strip().lower()
    if mode not in MODES:
        raise RuntimeError(f"PEPHUB_LIMITS_MODE must be one of {MODES}, not {mode!r}")
    return AccessSettings(
        mode=mode,
        client_ip_header=(os.getenv("PEPHUB_CLIENT_IP_HEADER") or "").strip(),
        anon_per_minute=_int("PEPHUB_ANON_PER_MINUTE", 60),
        anon_per_day=_int("PEPHUB_ANON_PER_DAY", 1000),
        user_per_minute=_int("PEPHUB_USER_PER_MINUTE", 300),
        user_per_day=_int("PEPHUB_USER_PER_DAY", 5000),
        anon_search_per_minute=_int("PEPHUB_ANON_SEARCH_PER_MINUTE", 10),
        user_search_per_minute=_int("PEPHUB_USER_SEARCH_PER_MINUTE", 30),
    )
