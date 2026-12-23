# embedclient 1.4.0 (vendored). Do not edit this copy: edit the source and
# re-vendor with the source repo's scripts/vendor_embedclient.py.
"""The errors :class:`EmbedClient` raises. Every one is an :class:`EmbedError`."""

from __future__ import annotations


class EmbedError(Exception):
    """Base class of every error this package raises."""


class EmbedConfigError(EmbedError):
    """The setup is wrong: no URL or key, a rejected key, a wrong model route.

    Retrying will not help; a person has to change the configuration. The
    client remembers a rejected key (401/403) and a wrong route (404) and
    raises again at once, without a request, until the process restarts.
    """


class EmbedModelMismatch(EmbedConfigError):
    """The server answers with another model, size, dtype or truncation than expected."""


class EmbedInputError(EmbedError):
    """The server refused this input (400, 413 or 422), or the client refused it
    before sending (for example an empty or unreadable BED file). Do not retry it
    unchanged.

    ``status`` is the server's HTTP status, or None when the client refused the
    input itself. ``reason`` is the explanation to show a user: the server's own
    words (its ``error`` text, without the ``error_type`` label) or a short
    sentence of the client's. It never holds the service's URL or a local path;
    ``str(error)`` may, and is for logs.
    """

    def __init__(
        self, message: str = "", *, status: int | None = None, reason: str | None = None
    ):
        super().__init__(message)
        self.status = status
        self.reason = message if reason is None else reason


class EmbedUnavailable(EmbedError):
    """The service could not answer in time: down, busy, rate limited or broken.

    ``retry_after`` is the number of seconds the server asked to wait, when it said.
    """

    def __init__(self, message: str = "", *, retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


class EmbedQuotaExceeded(EmbedUnavailable):
    """The daily quota of the key is used up. Never worth waiting for inside a call.

    ``reset_seconds`` is the time until the quota resets, when the server said.
    """

    def __init__(self, message: str = "", *, reset_seconds: float | None = None):
        super().__init__(message, retry_after=reset_seconds)
        self.reset_seconds = reset_seconds
