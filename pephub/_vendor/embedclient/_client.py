# embedclient 1.4.0 (vendored). Do not edit this copy: edit the source and
# re-vendor with the source repo's scripts/vendor_embedclient.py.
"""``EmbedClient``: one class for dense, sparse and region embeddings."""

from __future__ import annotations

import logging
import math
import os
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import httpx

from . import _local
from ._errors import (
    EmbedConfigError,
    EmbedError,
    EmbedInputError,
    EmbedModelMismatch,
    EmbedQuotaExceeded,
    EmbedUnavailable,
)

logger = logging.getLogger("embedclient")

KINDS = ("dense", "sparse", "region")
MODES = ("remote", "local")

#: Most texts one request carries; the server's own limit can only lower it.
MAX_BATCH = 64
DEFAULT_TIMEOUT_S = 60.0
DEFAULT_QUERY_TIMEOUT_S = 5.0
DEFAULT_MAX_INPUT_LENGTH = 256
_CONNECT_TIMEOUT_S = 5.0
_INFO_TIMEOUT_S = 10.0
_MAX_ATTEMPTS = 8
_DEFAULT_WAIT_S = 1.0
_MIN_WAIT_S = 0.5
_PROBE_TEXT = "embedclient probe"
#: How long a remembered 401/403/404 stands before the next call asks again.
_FORGET_FATAL_S = 60.0

# Test seams: the clock, the sleep, and a transport every shared client uses.
_sleep = time.sleep
_monotonic = time.monotonic
_TRANSPORT: httpx.BaseTransport | None = None


@dataclass(frozen=True)
class SparseVector:
    """A sparse vector: ``indices`` ascending, ``values`` the non-zero weights."""

    indices: list[int]
    values: list[float]


@dataclass(frozen=True)
class ServerInfo:
    """What :meth:`EmbedClient.check` learned about the server (or the local model)."""

    model: str | None
    dim: int | None
    dtype: str | None
    max_client_batch_size: int | None
    max_input_length: int | None
    raw: dict = field(default_factory=dict, repr=False)


@dataclass
class _Connection:
    """One keep-alive HTTP client per process and ``(base_url, api_key)``, and what it learned."""

    url: str
    http: httpx.Client
    pid: int
    has_key: bool
    #: Set by 401/403/404: every call in the next ``_FORGET_FATAL_S`` raises it,
    #: sending nothing; the first call after that asks the server again.
    fatal: EmbedConfigError | None = None
    fatal_at: float = 0.0
    #: The server's ``/info`` body, once read.
    info: dict | None = None
    #: Vector size of the first vector this server returned.
    dim: int | None = None
    #: True once a request completed, so a later broken socket may be a stale keep-alive.
    used: bool = False
    lock: threading.RLock = field(default_factory=threading.RLock)


_LOCK = threading.Lock()
_CONNECTIONS: dict[tuple[str, str | None], _Connection] = {}


def _new_http(url: str, api_key: str | None) -> httpx.Client:
    headers = {"Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    # A proxy may cap open connections per client IP, shared by every service on
    # the host, and a new TLS connection is slow: few, long-lived connections.
    limits = httpx.Limits(
        max_connections=4, max_keepalive_connections=2, keepalive_expiry=60.0
    )
    # httpx ignores ``limits`` once a transport is given, so the default transport
    # carries them. retries=0: _request retries failed connects itself, inside the
    # caller's deadline (httpcore's own retry would give a second full connect timeout).
    transport = _TRANSPORT or httpx.HTTPTransport(retries=0, limits=limits)
    logger.info("new HTTP client for %s", url)
    return httpx.Client(
        base_url=url, headers=headers, limits=limits, transport=transport
    )


def _connection(url: str, api_key: str | None) -> _Connection:
    """The shared connection for ``(url, api_key)``; rebuilt in a forked child."""
    pid = os.getpid()
    with _LOCK:
        conn = _CONNECTIONS.get((url, api_key))
        if conn is not None and conn.pid == pid:
            return conn
        fresh = _Connection(
            url=url, http=_new_http(url, api_key), pid=pid, has_key=bool(api_key)
        )
        if (
            conn is not None
        ):  # a forked child must not share sockets; what was learned holds
            fresh.fatal, fresh.fatal_at = conn.fatal, conn.fatal_at
            fresh.info, fresh.dim = conn.info, conn.dim
        _CONNECTIONS[(url, api_key)] = fresh
        return fresh


def reset_connections() -> None:
    """Close and forget every shared client and every remembered error. For tests and shutdown."""
    with _LOCK:
        conns = list(_CONNECTIONS.values())
        _CONNECTIONS.clear()
    for conn in conns:
        if conn.pid != os.getpid():
            continue  # a parent's client: closing it here would touch its sockets
        try:
            conn.http.close()
        except Exception:  # best effort; the client is dropped anyway
            logger.debug(
                "could not close the HTTP client for %s", conn.url, exc_info=True
            )


def _seconds(value: Any, what: str) -> float:
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        seconds = math.nan
    if not math.isfinite(seconds) or seconds <= 0:
        raise EmbedConfigError(
            f"{what} must be a positive number of seconds, got {value!r}"
        )
    return seconds


def _server_error(resp: httpx.Response) -> str:
    """The server's ``{"error", "error_type"}`` as text, else the start of the body."""
    try:
        payload = resp.json()
    except ValueError:
        payload = None
    if isinstance(payload, dict) and ("error" in payload or "error_type" in payload):
        kind = payload.get("error_type")
        text = str(payload.get("error") or "")
        return f"{kind}: {text}" if kind else text
    return (resp.text or "")[:300]


def _refusal_reason(resp: httpx.Response) -> str:
    """The server's own explanation of a refused input, safe to show a user: its
    ``error`` text without the ``error_type`` label, never the URL. A short
    sentence when the body has none (for example a proxy's HTML page)."""
    try:
        payload = resp.json()
    except ValueError:
        payload = None
    error = payload.get("error") if isinstance(payload, dict) else None
    if isinstance(error, str) and error.strip():
        return error.strip()
    return f"the embedding server refused this input ({resp.status_code})"


def _header_number(resp: httpx.Response, name: str) -> float | None:
    try:
        value = float(resp.headers.get(name, ""))
    except ValueError:
        return None
    return value if math.isfinite(value) and value >= 0 else None


def _retry_after(resp: httpx.Response) -> float:
    """Seconds the server asked to wait: 1 when missing or unparseable, at least 0.5."""
    wait = _header_number(resp, "Retry-After")
    return max(_MIN_WAIT_S, wait) if wait else _DEFAULT_WAIT_S


def _human_seconds(seconds: float) -> str:
    hours, rest = divmod(int(seconds), 3600)
    return f"{hours}h{rest // 60:02d}m" if hours else f"{max(1, rest // 60)}m"


def _is_number(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


class EmbedClient:
    """Embeddings for one model, from a remote service or computed locally.

    ``kind`` is ``"dense"``, ``"sparse"`` (SPLADE) or ``"region"`` (a BED file to
    one vector). Remote mode needs only ``httpx``; local mode imports fastembed
    (text) or geniml (regions) when first used. The constructor does no I/O.

    Where to send requests: ``url`` is the full base of this model's routes and
    wins; else ``root`` is the service root and the model's path is added
    (``<root>/tei/<model>``, or ``<root>/r2v/<model>`` for regions).

    Every call has a time budget, retry waits included: ``timeout`` (default 60 s)
    for one request of at most 64 texts or one BED file, ``query_timeout``
    (default 5 s, never more than ``timeout``) for :meth:`embed_query` and
    :meth:`embed_sparse_query`, and for the first check of a server in
    ``embed_bed(query=True)``. The first call to a server reads its ``/info``
    inside that call's budget. One HTTP client per process and
    ``(base_url, api_key)`` is shared by all instances. A rejected key or a
    wrong route is remembered for a minute: calls in that minute raise at once
    without sending anything, and the first one after it asks again.

    Local mode only: ``local_engine`` (sparse: ``"fastembed"``, the default, or
    ``"sentence-transformers"``, whose ``model`` is the full repo name),
    ``max_length`` (dense token limit; the library's default when unset),
    ``batch_size``, ``threads``, ``cache_dir`` and ``enable_cpu_mem_arena``
    (fastembed: onnxruntime's CPU memory arena; off returns memory after each
    batch) are passed to the library as given, so a caller can reproduce its
    existing local vectors and memory behavior exactly.

    ``expected_dim``, ``expected_dtype`` (``"float32"`` unless told otherwise;
    ``None`` skips it) and ``max_input_length`` (dense only; ``None`` skips it)
    make :meth:`check` and the first embed refuse a server that would produce
    vectors unlike the ones already stored. A caller that knowingly uses a
    quantized server names its dtype, e.g. ``expected_dtype="int8"``.
    """

    def __init__(
        self,
        model: str,
        *,
        kind: str = "dense",
        url: str | None = None,
        root: str | None = None,
        api_key: str | None = None,
        timeout: float | None = None,
        query_timeout: float | None = None,
        mode: str | None = None,
        expected_dim: int | None = None,
        expected_dtype: str | None = "float32",
        max_input_length: int | None = DEFAULT_MAX_INPUT_LENGTH,
        local_engine: str | None = None,
        max_length: int | None = None,
        batch_size: int | None = None,
        threads: int | None = None,
        cache_dir: str | os.PathLike | None = None,
        enable_cpu_mem_arena: bool | None = None,
    ):
        if not model or not isinstance(model, str):
            raise EmbedConfigError("model must be a non-empty string")
        if kind not in KINDS:
            raise EmbedConfigError(
                f"kind must be one of {', '.join(KINDS)}, got {kind!r}"
            )
        mode = mode or "remote"
        if mode not in MODES:
            raise EmbedConfigError(f"mode must be 'remote' or 'local', got {mode!r}")
        self.model = model
        self.kind = kind
        self.mode = mode
        self.expected_dim = expected_dim
        if local_engine not in (None, "fastembed", "sentence-transformers"):
            raise EmbedConfigError(
                f"local_engine must be 'fastembed' or 'sentence-transformers', got {local_engine!r}"
            )
        if local_engine == "sentence-transformers" and kind != "sparse":
            raise EmbedConfigError(
                "local_engine='sentence-transformers' is for sparse models only"
            )
        #: Local mode only; unset values leave the library's own default.
        self._local_opts = {
            "engine": local_engine,
            "max_length": max_length,
            "threads": threads,
            "cache_dir": None if cache_dir is None else str(cache_dir),
            "mem_arena": enable_cpu_mem_arena,
        }
        self._local_batch = batch_size
        self.max_input_length = max_input_length
        self.expected_dtype = expected_dtype
        self.timeout = (
            DEFAULT_TIMEOUT_S if timeout is None else _seconds(timeout, "timeout")
        )
        self.query_timeout = min(
            DEFAULT_QUERY_TIMEOUT_S
            if query_timeout is None
            else _seconds(query_timeout, "query_timeout"),
            self.timeout,
        )
        #: The label callers store next to vectors: the same in both modes for text.
        self.stored_name = f"r2v:{model}" if kind == "region" else f"fastembed:{model}"
        self._api_key = api_key  # never in repr, describe() or an error
        #: The full base of this model's routes ("" in local mode).
        self.base_url = ""
        if mode == "remote":
            self.base_url = self._resolve_url(url, root, kind, model)
            if api_key is None:
                raise EmbedConfigError(
                    "no API key: set EMBEDDING_API_KEY (or pass api_key=; '' sends none)"
                )

    @staticmethod
    def _resolve_url(url: str | None, root: str | None, kind: str, model: str) -> str:
        var = f"EMBEDDING_{kind.upper()}_URL"
        if url:
            base, source = url.strip().rstrip("/"), var
        elif root:
            route = "r2v" if kind == "region" else "tei"
            base, source = (
                f"{root.strip().rstrip('/')}/{route}/{model}",
                "EMBEDDING_URL",
            )
        else:
            raise EmbedConfigError(
                f"no service URL: set EMBEDDING_URL (or {var} for one model)"
            )
        if not base.startswith(("http://", "https://")):
            raise EmbedConfigError(
                f"{source} must start with http:// or https://, got {base!r}"
            )
        return base

    @classmethod
    def from_env(
        cls, model: str, *, kind: str = "dense", **overrides: Any
    ) -> EmbedClient:
        """Build from ``EMBEDDING_URL``, ``EMBEDDING_<KIND>_URL``, ``EMBEDDING_API_KEY``,
        ``EMBEDDING_TIMEOUT``, ``EMBEDDING_QUERY_TIMEOUT`` and ``EMBEDDING_MODE``.

        Empty values count as unset. Keyword ``overrides`` (any constructor
        argument) win over the environment. For the settings the environment
        also gives (``url``, ``root``, ``api_key``, ``mode``, ``timeout``,
        ``query_timeout``) an override of ``None`` means "use the environment";
        for every other argument ``None`` is passed on as given, so
        ``expected_dtype=None`` or ``max_input_length=None`` skips that check.
        """
        if kind not in KINDS:
            raise EmbedConfigError(
                f"kind must be one of {', '.join(KINDS)}, got {kind!r}"
            )

        def get(name: str) -> str | None:
            return (os.environ.get(name) or "").strip() or None

        kw: dict[str, Any] = {
            "url": get(f"EMBEDDING_{kind.upper()}_URL"),
            "root": get("EMBEDDING_URL"),
            "api_key": get("EMBEDDING_API_KEY"),
            "mode": get("EMBEDDING_MODE"),
        }
        for name, var in (
            ("timeout", "EMBEDDING_TIMEOUT"),
            ("query_timeout", "EMBEDDING_QUERY_TIMEOUT"),
        ):
            raw = get(var)
            if raw is not None:
                kw[name] = _seconds(raw, var)
        from_environment = {
            "url",
            "root",
            "api_key",
            "mode",
            "timeout",
            "query_timeout",
        }
        kw.update(
            {
                k: v
                for k, v in overrides.items()
                if v is not None or k not in from_environment
            }
        )
        return cls(model, kind=kind, **kw)

    def __repr__(self) -> str:
        return f"EmbedClient({self.model!r}, kind={self.kind!r}, mode={self.mode!r})"

    def describe(self) -> str:
        """One line for logs; never the key."""
        if self.mode == "local":
            library = "geniml" if self.kind == "region" else "fastembed"
            return f"local {library} {self.model}"
        return f"remote {self.model} at {self.base_url}"

    def close(self) -> None:
        """Close the shared HTTP client of this base URL (every instance using it)."""
        if self.mode != "remote":
            return
        with _LOCK:
            conn = _CONNECTIONS.pop((self.base_url, self._api_key), None)
        if conn is not None and conn.pid == os.getpid():
            conn.http.close()

    # --- public calls -------------------------------------------------------

    def check(self) -> ServerInfo:
        """Read the server's description and refuse a model that is not the expected one.

        Raises :class:`EmbedModelMismatch` (another model, size, dtype or
        truncation), :class:`EmbedConfigError` (a rejected key, a wrong route)
        and :class:`EmbedUnavailable` (the server cannot be reached). A dense
        model also embeds one probe text to learn the vector size.
        """
        if self.mode == "local":
            return self._check_local()
        conn = self._conn()
        with conn.lock:
            conn.info = self._get_info(conn)
            self._validate(conn, conn.info)
            if self.kind == "dense":
                probe = self._post_texts(
                    conn, "/embed", [_PROBE_TEXT], self.query_timeout
                )
                self._note_dim(conn, len(probe[0]))
            info = self._server_info(conn, conn.info)
        logger.info("embedding ready: %s", self.describe())
        return info

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Dense vectors, one per text, in the order given. ``[]`` for no texts."""
        self._need("dense", "embed")
        return self._texts(texts, self.timeout)

    def embed_query(self, text: str) -> list[float]:
        """One dense vector for one text, with the short query budget."""
        self._need("dense", "embed_query")
        return self._texts([text], self.query_timeout)[0]

    def embed_sparse(self, texts: Sequence[str]) -> list[SparseVector]:
        """Sparse (SPLADE) vectors, one per text, in the order given."""
        self._need("sparse", "embed_sparse")
        return self._texts(texts, self.timeout)

    def embed_sparse_query(self, text: str) -> SparseVector:
        """One sparse vector for one text (a search query), with the short query budget."""
        self._need("sparse", "embed_sparse_query")
        return self._texts([text], self.query_timeout)[0]

    def embed_bed(
        self,
        bed: bytes | str | os.PathLike | Any,
        *,
        pooling: str = "mean",
        query: bool = False,
    ) -> list[float] | list[list[float]]:
        """The vector of one BED file, given as ``bytes`` (plain or gzip) or a path;
        in local mode also a gtars ``RegionSet``.

        ``pooling="mean"`` returns one vector for the whole set; ``"none"``
        returns one per region, sorted by chromosome and start.

        ``query=True`` is for a BED file a user is waiting on (a search). A
        server that has not answered yet gets about ``query_timeout`` for its
        first check, including any wait for another call that is checking it.
        The upload itself still gets ``timeout``, since a large file takes longer
        than a text query.
        """
        self._need("region", "embed_bed")
        if pooling not in ("mean", "none"):
            raise EmbedInputError(f"pooling must be 'mean' or 'none', got {pooling!r}")
        if not isinstance(bed, (bytes, bytearray, memoryview, str, os.PathLike)):
            # a gtars RegionSet: local mode embeds it as it is
            if self.mode == "local":
                return _local.embed_bed(self.model, bed, pooling, self._local_opts)
            raise EmbedInputError(
                "a RegionSet is embedded in local mode only; send its BED file"
            )
        if isinstance(bed, (bytes, bytearray, memoryview)):
            data = bytes(bed)
        else:
            try:
                with open(bed, "rb") as f:
                    data = f.read()
            except OSError as e:
                raise EmbedInputError(
                    f"cannot read the BED file {bed!r}: {e}",
                    reason="cannot read the BED file"
                    + (f": {e.strerror}" if e.strerror else ""),
                ) from e
        if not data:
            raise EmbedInputError("the BED file is empty")
        if self.mode == "local":
            return _local.embed_bed(self.model, data, pooling, self._local_opts)
        conn = self._conn()
        start = _monotonic()
        self._ensure_checked(
            conn, start + (self.query_timeout if query else self.timeout)
        )
        body = self._request(
            conn,
            "POST",
            "/embed_bed",
            self.timeout,
            deadline=None if query else start + self.timeout,
            params={"pooling": pooling},
            content=data,
            headers={"Content-Type": "application/octet-stream"},
        )
        rows = body.get("embeddings") if isinstance(body, dict) else None
        ok = (
            isinstance(rows, list)
            and rows
            and all(isinstance(r, list) and r and all(map(_is_number, r)) for r in rows)
            and len({len(r) for r in rows}) == 1
            and (pooling == "none" or len(rows) == 1)
        )
        if not ok:
            raise EmbedUnavailable(
                f"unexpected response shape from {conn.url}/embed_bed"
            )
        vectors = [[float(x) for x in r] for r in rows]
        self._note_dim(conn, len(vectors[0]))
        return vectors[0] if pooling == "mean" else vectors

    # --- text path ----------------------------------------------------------

    def _need(self, kind: str, op: str) -> None:
        if self.kind != kind:
            raise EmbedConfigError(
                f"{op}() needs a client of kind {kind!r}, not {self.kind!r}"
            )

    def _texts(self, texts: Sequence[str], budget: float) -> list:
        texts = list(texts)
        if not texts:
            return []
        if not all(isinstance(t, str) for t in texts):
            raise EmbedInputError("texts must be strings")
        if self.mode == "local":
            if self.kind == "dense":
                return _local.embed_dense(
                    self.model, texts, self._local_opts, self._local_batch
                )
            return [
                SparseVector(i, v)
                for i, v in _local.embed_sparse(
                    self.model, texts, self._local_opts, self._local_batch
                )
            ]
        conn = self._conn()
        # the first request's budget covers the first check
        deadline = _monotonic() + budget
        self._ensure_checked(conn, deadline)
        size = MAX_BATCH
        server_max = (conn.info or {}).get("max_client_batch_size")
        if isinstance(server_max, int) and server_max > 0:
            size = min(size, server_max)
        route = "/embed" if self.kind == "dense" else "/embed_sparse"
        out: list = []
        for i in range(0, len(texts), size):
            first = deadline if i == 0 else None
            out.extend(
                self._post_texts(conn, route, texts[i : i + size], budget, first)
            )
        if self.kind == "dense":
            self._note_dim(conn, len(out[0]))
        return out

    def _post_texts(
        self,
        conn: _Connection,
        route: str,
        texts: list[str],
        budget: float,
        deadline: float | None = None,
    ) -> list:
        body = self._request(
            conn,
            "POST",
            route,
            budget,
            deadline=deadline,
            json={"inputs": texts, "truncate": True},
        )
        bad = EmbedUnavailable(f"unexpected response shape from {conn.url}{route}")
        if not isinstance(body, list) or len(body) != len(texts):
            raise bad
        if route == "/embed":
            ok = (
                all(isinstance(v, list) and v and all(map(_is_number, v)) for v in body)
                and len({len(v) for v in body}) == 1
            )
            if not ok:
                raise bad
            return [[float(x) for x in v] for v in body]
        out = []
        for row in body:
            if not isinstance(row, list) or not all(
                isinstance(p, dict)
                and isinstance(p.get("index"), int)
                and _is_number(p.get("value"))
                for p in row
            ):
                raise bad
            pairs = sorted(
                (p["index"], float(p["value"])) for p in row if p["value"] != 0
            )
            out.append(SparseVector([i for i, _ in pairs], [v for _, v in pairs]))
        return out

    # --- connection and checks ----------------------------------------------

    def _conn(self) -> _Connection:
        conn = _connection(self.base_url, self._api_key)
        self._raise_fatal(conn)
        return conn

    @staticmethod
    def _raise_fatal(conn: _Connection) -> None:
        if conn.fatal is None:
            return
        if _monotonic() - conn.fatal_at >= _FORGET_FATAL_S:
            # A proxy's 404 or 403 during a redeploy passes: ask again.
            conn.fatal = None
            return
        # A fresh instance, so one remembered error does not grow a traceback forever.
        raise type(conn.fatal)(*conn.fatal.args)

    @staticmethod
    def _remember(conn: _Connection, error: EmbedConfigError) -> EmbedConfigError:
        conn.fatal, conn.fatal_at = error, _monotonic()
        return error

    def _ensure_checked(self, conn: _Connection, deadline: float) -> None:
        """Read ``/info`` once per connection and check it, before any vector is used.

        The first check counts against the calling request's ``deadline``. Both
        waiting for another call that is checking the same server and reading
        ``/info`` (at most 10 s) count, so a call gives up at about the end of its
        own budget, and calls do not queue one behind another while a server is
        down.
        """
        if conn.info is None:
            if not conn.lock.acquire(timeout=max(0.0, deadline - _monotonic())):
                raise EmbedUnavailable(
                    f"the service at {conn.url} has not answered yet; "
                    "another call is still checking it"
                )
            try:
                self._raise_fatal(conn)
                if conn.info is None:
                    left = deadline - _monotonic()
                    if left <= 0:
                        raise EmbedUnavailable(
                            f"the service at {conn.url} has not answered yet"
                        )
                    conn.info = self._get_info(conn, min(_INFO_TIMEOUT_S, left))
            finally:
                conn.lock.release()
        self._validate(conn, conn.info)

    def _get_info(self, conn: _Connection, budget: float = _INFO_TIMEOUT_S) -> dict:
        body = self._request(conn, "GET", "/info", budget)
        if not isinstance(body, dict):
            raise EmbedUnavailable(f"unexpected response shape from {conn.url}/info")
        return body

    def _server_info(self, conn: _Connection, body: dict) -> ServerInfo:
        def whole(x: Any) -> int | None:
            return x if isinstance(x, int) and not isinstance(x, bool) else None

        dim = whole(body.get("embedding_dim")) if self.kind == "region" else conn.dim
        served = body.get("served_model_name") or body.get("model_id")
        return ServerInfo(
            model=str(served) if served else None,
            dim=dim,
            dtype=body.get("model_dtype"),
            max_client_batch_size=whole(body.get("max_client_batch_size")),
            max_input_length=whole(body.get("max_input_length")),
            raw=body,
        )

    @staticmethod
    def _names(body: dict) -> set[str]:
        model_id = body.get("model_id")
        names = {body.get("served_model_name"), model_id}
        if isinstance(model_id, str):
            names.add(model_id.split("/")[-1])
        return {n for n in names if isinstance(n, str)}

    def _mismatch(self, conn: _Connection, what: str) -> EmbedModelMismatch:
        return EmbedModelMismatch(
            f"the service at {conn.url} {what}; expected {self.model!r}"
        )

    def _validate(self, conn: _Connection, body: dict) -> None:
        """Raise EmbedModelMismatch when ``/info`` describes something else than expected."""
        if self.model not in self._names(body):
            served = body.get("served_model_name")
            raise self._mismatch(conn, f"serves {served!r} ({body.get('model_id')})")
        if self.kind == "region":
            version = str(body.get("api_version", "1"))  # the region API v1 spec
            if version.split(".")[0] != "1":
                raise self._mismatch(
                    conn, f"speaks region API version {version}, not 1"
                )
            if body.get("model_type") != "region2vec":
                raise self._mismatch(conn, f"serves a {body.get('model_type')!r} model")
            dim = body.get("embedding_dim")
            if self.expected_dim is not None and dim != self.expected_dim:
                raise self._mismatch(
                    conn, f"returns {dim}-d vectors, not {self.expected_dim}-d"
                )
            return
        model_type = body.get("model_type")
        embedding = (
            model_type.get("embedding") if isinstance(model_type, dict) else None
        )
        if not isinstance(embedding, dict):
            raise self._mismatch(
                conn, f"serves no embedding model (model_type {model_type!r})"
            )
        splade = str(embedding.get("pooling") or "").lower() == "splade"
        if self.kind == "dense" and splade:
            raise self._mismatch(
                conn, "serves a sparse (SPLADE) model, not a dense one"
            )
        if self.kind == "sparse" and not splade:
            raise self._mismatch(
                conn, "serves a dense model, not a sparse (SPLADE) one"
            )
        dtype = body.get("model_dtype")
        wanted_dtype = self.expected_dtype
        if dtype is not None and wanted_dtype is not None and dtype != wanted_dtype:
            raise self._mismatch(conn, f"runs the model as {dtype}, not {wanted_dtype}")
        limit = body.get("max_input_length")
        wanted = self.max_input_length
        if (
            self.kind == "dense"
            and wanted is not None
            and limit is not None
            and limit != wanted
        ):
            raise self._mismatch(conn, f"truncates at {limit} tokens, not {wanted}")
        if self.expected_dim is not None and conn.dim not in (None, self.expected_dim):
            raise self._mismatch(
                conn, f"returns {conn.dim}-d vectors, not {self.expected_dim}-d"
            )

    def _note_dim(self, conn: _Connection, got: int) -> None:
        """Refuse vectors whose size is not the expected one or changed since the first answer."""
        wanted = {w for w in (self.expected_dim, conn.dim) if w is not None}
        if any(got != w for w in wanted):
            sizes = "/".join(map(str, sorted(wanted)))
            raise self._mismatch(conn, f"returns {got}-d vectors, not {sizes}-d")
        conn.dim = got

    def _check_local(self) -> ServerInfo:
        dim = None
        if self.kind == "dense":
            dim = len(
                _local.embed_dense(self.model, [_PROBE_TEXT], self._local_opts)[0]
            )
        elif self.kind == "sparse":
            _local.load("sparse", self.model, self._local_opts)
        else:
            model = _local.load("region", self.model, self._local_opts)
            dim = getattr(model, "embedding_dim", None)
        if (
            self.expected_dim is not None
            and dim is not None
            and dim != self.expected_dim
        ):
            raise EmbedModelMismatch(
                f"local model {self.model!r} makes {dim}-d vectors, not {self.expected_dim}-d"
            )
        return ServerInfo(
            self.model, dim if isinstance(dim, int) else None, "float32", None, None
        )

    # --- the request loop -----------------------------------------------------

    def _request(
        self,
        conn: _Connection,
        method: str,
        path: str,
        budget: float,
        *,
        deadline: float | None = None,
        **kw: Any,
    ) -> Any:
        """One request, retried until ``deadline`` (default: ``budget`` seconds
        from now); the parsed JSON of a 200."""
        start = _monotonic()
        deadline = start + budget if deadline is None else deadline
        broken_retried = False
        sent = False
        for attempt in range(_MAX_ATTEMPTS):
            remaining = deadline - _monotonic()
            if remaining <= 0:
                break
            timeout = httpx.Timeout(
                remaining, connect=min(_CONNECT_TIMEOUT_S, remaining)
            )
            sent = True
            try:
                resp = conn.http.request(method, path, timeout=timeout, **kw)
            except (httpx.ConnectError, httpx.ConnectTimeout) as e:
                wait = min(0.5 * (attempt + 1), 2.0)
                last = attempt == _MAX_ATTEMPTS - 1
                if last or wait >= deadline - _monotonic():
                    raise EmbedUnavailable(
                        f"the service at {conn.url} is unreachable: {e!r}"
                    ) from e
                _sleep(wait)
                continue
            except httpx.TimeoutException as e:
                raise EmbedUnavailable(
                    f"the service at {conn.url} timed out after "
                    f"{_monotonic() - start:.1f}s"
                ) from e
            except (httpx.RemoteProtocolError, httpx.ReadError) as e:
                if conn.used and not broken_retried and attempt < _MAX_ATTEMPTS - 1:
                    broken_retried = (
                        True  # a stale keep-alive socket; embedding is idempotent
                    )
                    logger.info("connection to %s broke; retrying once", conn.url)
                    continue
                raise EmbedUnavailable(
                    f"the connection to {conn.url} broke: {e!r}"
                ) from e
            except httpx.HTTPError as e:
                raise EmbedUnavailable(
                    f"the service at {conn.url} failed: {e!r}"
                ) from e
            conn.used = True
            status = resp.status_code
            if status == 200:
                try:
                    return resp.json()
                except ValueError as e:
                    raise EmbedUnavailable(
                        f"the service at {conn.url}{path} sent a body that is not JSON"
                    ) from e
            if status in (429, 503):
                wait = self._wait_or_raise(conn, resp, deadline - _monotonic())
                if attempt == _MAX_ATTEMPTS - 1:
                    break  # no sleep after the last attempt
                logger.info("%s answered %s; retrying in %.1fs", conn.url, status, wait)
                _sleep(wait)
                continue
            raise self._status_error(conn, resp, path)
        if not sent:  # the first check used up the deadline
            raise EmbedUnavailable(
                f"no time was left to call {conn.url}{path} after checking the server"
            )
        raise EmbedUnavailable(
            f"the service at {conn.url} stayed busy for "
            f"{_monotonic() - start:.1f}s; gave up"
        )

    @staticmethod
    def _wait_or_raise(conn: _Connection, resp: httpx.Response, left: float) -> float:
        """Seconds to sleep before retrying a 429/503, or the error that ends the call."""
        status = resp.status_code
        wait = _retry_after(resp)
        if status == 429 and "X-Quota-Limit" in resp.headers:
            remaining = _header_number(resp, "X-Quota-Remaining")
            if remaining == 0 or wait >= left:
                reset = _header_number(resp, "X-Quota-Reset") or _header_number(
                    resp, "Retry-After"
                )
                when = f"; it resets in about {_human_seconds(reset)}" if reset else ""
                raise EmbedQuotaExceeded(
                    f"the daily quota for this key at {conn.url} is used up{when}",
                    reset_seconds=reset,
                )
        if wait >= left:
            what = "rate limited" if status == 429 else "busy"
            raise EmbedUnavailable(
                f"the service at {conn.url} is {what} ({status} {_server_error(resp)}); "
                f"it asked to wait {wait:.0f}s, more than the time left",
                retry_after=wait,
            )
        return wait

    def _status_error(
        self, conn: _Connection, resp: httpx.Response, path: str
    ) -> EmbedError:
        status = resp.status_code
        where = f"{conn.url}{path}"
        if status in (401, 403):
            if not conn.has_key:
                why = "no API key is set (EMBEDDING_API_KEY)"
            elif status == 401:
                why = "it rejected the API key (EMBEDDING_API_KEY)"
            else:
                why = f"the API key may not use this model: {_server_error(resp)}"
            return self._remember(
                conn,
                EmbedConfigError(f"the service at {conn.url} answered {status}: {why}"),
            )
        if status == 404:
            return self._remember(
                conn,
                EmbedConfigError(
                    f"no model at {where} (404); check the model name and the service URL"
                ),
            )
        if status in (400, 413, 422):
            return EmbedInputError(
                f"{where} refused the request ({status} {_server_error(resp)})",
                status=status,
                reason=_refusal_reason(resp),
            )
        return EmbedUnavailable(f"{where} answered {status} {_server_error(resp)}")
