"""Sliding-window counters and the client address, in process memory.

Correct only because PEPhub runs ONE process: two would let each allow the
full limit. Counters reset on restart.
"""

from __future__ import annotations

import hashlib
import ipaddress
import math
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Callable

from fastapi import Request

from .settings import get_settings


def _retry_after(seconds: float) -> int:
    return max(1, math.ceil(seconds))


class SlidingWindowLimiter:
    """Sliding-window counters keyed by a string, in process memory.

    Thread-safe (sync dependencies run in the threadpool). Memory is bounded:
    every 1024 operations idle keys are swept, and over ``max_keys`` the
    least-recently-touched keys are dropped. Under a flood of distinct keys,
    eviction can reset an attacker's own counter.
    """

    _SWEEP_EVERY = 1024

    def __init__(
        self, max_keys: int = 50_000, *, clock: Callable[[], float] = time.monotonic
    ):
        self.max_keys = max_keys
        self._clock = clock
        self._lock = threading.Lock()
        self._keys: OrderedDict[str, deque[float]] = OrderedDict()
        self._ops = 0

    def _prune(self, q: deque[float], window: float, now: float) -> None:
        cutoff = now - window
        while q and q[0] <= cutoff:
            q.popleft()

    def _entry(self, key: str) -> deque[float]:
        q = self._keys.get(key)
        if q is None:
            q = self._keys[key] = deque()
        else:
            self._keys.move_to_end(key)
        return q

    def _maybe_sweep(self, window: float, now: float) -> None:
        self._ops += 1
        if self._ops % self._SWEEP_EVERY == 0:
            empty = []
            for k, q in self._keys.items():
                self._prune(q, window, now)
                if not q:
                    empty.append(k)
            for k in empty:
                del self._keys[k]
        while len(self._keys) > self.max_keys:
            self._keys.popitem(last=False)

    def hit(self, key: str, count: int, window_s: float) -> tuple[bool, int, int]:
        """Count one event: ``(allowed, remaining, retry_after)``. A refused
        event is not counted. ``retry_after`` is the seconds until the oldest
        counted event leaves the window (0 when nothing is counted)."""
        with self._lock:
            now = self._clock()
            q = self._entry(key)
            self._prune(q, window_s, now)
            if len(q) >= count:
                self._maybe_sweep(window_s, now)
                return False, 0, _retry_after(q[0] + window_s - now)
            q.append(now)
            self._maybe_sweep(window_s, now)
            return True, count - len(q), _retry_after(q[0] + window_s - now)

    def reset(self) -> None:
        with self._lock:
            self._keys.clear()
            self._ops = 0


def ip_key(ip: str) -> str:
    """The limiter key for an address: the address itself, or its /64 for IPv6."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    if addr.version == 6:
        return str(ipaddress.ip_network(f"{addr}/64", strict=False).network_address)
    return addr.compressed


def bucket_tag(bucket: str) -> str:
    """A short stable tag for a bucket, so the log can count distinct callers
    without holding an address or a login."""
    return hashlib.sha256(bucket.encode()).hexdigest()[:10]


def client_ip(request: Request) -> str:
    """The client IP to key limits on. Never returns unbounded attacker text.

    Trusts a forwarding header only when ``PEPHUB_CLIENT_IP_HEADER`` names one
    (the proxy must overwrite it on every request); else the socket peer.
    """
    header = get_settings().client_ip_header
    if header:
        raw = request.headers.get(header)
        if raw:
            first = raw.split(",")[0].strip()
            try:
                return ipaddress.ip_address(first).compressed
            except ValueError:
                pass
    if request.client is not None and request.client.host:
        return request.client.host
    return "unknown"
