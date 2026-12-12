# embedclient 1.2.0 (vendored). Do not edit this copy: edit the source and
# re-vendor with the source repo's scripts/vendor_embedclient.py.
"""One client for a text and region embedding service.

``EmbedClient`` talks to a service that speaks the Hugging Face Text Embeddings
Inference (TEI) API for text (``/tei/<model>``) and a small region API for BED
files (``/r2v/<model>``), or runs the model locally. Only ``httpx`` is
required; local mode imports fastembed or geniml lazily.
"""

from ._client import EmbedClient, ServerInfo, SparseVector, reset_connections
from ._errors import (
    EmbedConfigError,
    EmbedError,
    EmbedInputError,
    EmbedModelMismatch,
    EmbedQuotaExceeded,
    EmbedUnavailable,
)

__version__ = "1.2.0"

__all__ = [
    "EmbedClient",
    "EmbedConfigError",
    "EmbedError",
    "EmbedInputError",
    "EmbedModelMismatch",
    "EmbedQuotaExceeded",
    "EmbedUnavailable",
    "ServerInfo",
    "SparseVector",
    "__version__",
    "reset_connections",
]
