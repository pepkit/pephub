"""
Query encoders for semantic search.

``EmbedEncoder`` is the one adapter over the vendored ``EmbedClient``. In remote
mode it calls servers that speak the Hugging Face Text Embeddings Inference (TEI)
API, one base URL per model. In local mode it loads the models in this process:
dense with fastembed (``max_length=512``) and sparse with sentence-transformers'
``SparseEncoder``. The ML libraries are imported only when a local model loads,
so remote mode never loads fastembed, sentence-transformers or torch.
"""

import logging
import os
from typing import List, Optional, Protocol

from qdrant_client.models import SparseVector

from ._vendor.embedclient import (
    EmbedClient,
    EmbedConfigError,
    EmbedError,
    EmbedInputError,
    EmbedModelMismatch,
    EmbedUnavailable,
)
from .const import PKG_NAME

_LOGGER = logging.getLogger(PKG_NAME)

DEFAULT_TIMEOUT = 10  # seconds for one request, retries included
DENSE_MAX_LENGTH = 512  # tokens; what the index was built with


class EncoderError(Exception):
    """Base class for embedding errors."""


class EncoderConfigError(EncoderError):
    """Bad settings, missing ML libraries, a rejected API key, or the wrong route."""


class EncoderModelMismatch(EncoderConfigError):
    """The server or local model is not the one the Qdrant index was built with."""


class EncoderUnavailable(EncoderError):
    """The embedding server is unreachable, failing, or sent a bad response."""


class EncoderInputError(EncoderError):
    """The embedding server rejected the query text."""


class Encoder(Protocol):
    has_sparse: bool

    def embed_dense(self, text: str) -> List[float]: ...

    def embed_sparse(self, text: str) -> Optional[SparseVector]: ...

    def check(self) -> None: ...

    def describe(self) -> str: ...


def _map_errors(fn, *args):
    """Call fn, raising the matching Encoder error for any embedclient error."""
    try:
        return fn(*args)
    except EmbedModelMismatch as e:  # before EmbedConfigError, its parent
        raise EncoderModelMismatch(str(e)) from e
    except EmbedConfigError as e:
        raise EncoderConfigError(str(e)) from e
    except EmbedInputError as e:
        raise EncoderInputError(str(e)) from e
    except EmbedUnavailable as e:  # includes EmbedQuotaExceeded
        raise EncoderUnavailable(str(e)) from e
    except EmbedError as e:
        raise EncoderError(str(e)) from e


def _env_seconds(name: str) -> Optional[float]:
    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError as e:
        raise EncoderConfigError(f"{name} must be a number, got {raw!r}") from e


def _timeout() -> float:
    return _env_seconds("EMBEDDING_TIMEOUT") or DEFAULT_TIMEOUT


class EmbedEncoder(Encoder):
    """
    Embed queries with a dense and an optional sparse ``EmbedClient``. The
    constructor does no network I/O and loads no model; call ``check()`` at
    startup to confirm the servers (or local models) are the expected ones.

    ``mode`` is ``"remote"`` (needs ``dense_url``; ``sparse_url`` turns on sparse)
    or ``"local"`` (sparse always on).
    """

    def __init__(
        self,
        dense_model: str,
        sparse_model: str,
        mode: str = "remote",
        dense_url: Optional[str] = None,
        sparse_url: Optional[str] = None,
        api_key: Optional[str] = None,
    ):
        self.mode = mode
        timeout = _timeout()
        # An empty key sends no key. The constructor is used rather than from_env,
        # which drops None arguments (max_input_length=None, expected_dtype=None).
        common = dict(
            mode=mode,
            api_key=api_key or "",
            timeout=timeout,
            query_timeout=_env_seconds("EMBEDDING_QUERY_TIMEOUT"),
        )
        self._dense = _map_errors(
            lambda: EmbedClient(
                dense_model,
                kind="dense",
                url=dense_url,
                # a remote server may truncate elsewhere; check() warns instead
                max_input_length=None,
                max_length=DENSE_MAX_LENGTH,
                **common,
            )
        )
        self._sparse: Optional[EmbedClient] = None
        if mode == "local" or sparse_url:
            self._sparse = _map_errors(
                lambda: EmbedClient(
                    sparse_model,
                    kind="sparse",
                    url=sparse_url,
                    local_engine="sentence-transformers",
                    # a quantized server is allowed; check() warns instead
                    expected_dtype=None,
                    **common,
                )
            )

    @property
    def has_sparse(self) -> bool:
        return self._sparse is not None

    def embed_dense(self, text: str) -> List[float]:
        return _map_errors(self._dense.embed_query, text)

    def embed_sparse(self, text: str) -> Optional[SparseVector]:
        if self._sparse is None:
            return None
        vector = _map_errors(self._sparse.embed_sparse_query, text)
        return SparseVector(indices=list(vector.indices), values=list(vector.values))

    def check(self) -> None:
        infos = {"dense": _map_errors(self._dense.check)}
        if self._sparse is not None:
            infos["sparse"] = _map_errors(self._sparse.check)
        if self.mode != "remote":
            return
        notes = []
        for kind, info in infos.items():
            if info.dtype and info.dtype != "float32":
                notes.append(f"{kind} runs as {info.dtype}, not float32")
            if kind == "dense" and info.max_input_length not in (
                None,
                DENSE_MAX_LENGTH,
            ):
                notes.append(
                    f"dense truncates at {info.max_input_length} tokens, "
                    f"not {DENSE_MAX_LENGTH}"
                )
        if notes:
            _LOGGER.warning(
                "Embedding server differs from the model the index was built "
                "with; search results will differ: " + "; ".join(notes)
            )

    def describe(self) -> str:
        sparse = self._sparse.describe() if self._sparse else "off"
        return f"dense={self._dense.describe()}, sparse={sparse}"
