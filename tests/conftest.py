"""Tests run with or without a database.

pephub.dependencies opens a database connection at import. Without a database
the connection is faked, and the tests that need a real one are skipped.

Telltale is turned on for the whole run, in a throwaway SQLite file. Its
settings are set here, before any test imports pephub, because
pephub/telltale_app.py reads them at import. They are assigned, not defaulted,
so a developer's own TELLTALE_DB_URL is never written to.
"""

import os
import socket
import tempfile
from unittest import mock

_TELLTALE_DIR = tempfile.mkdtemp(prefix="pephub-telltale-test-")
os.environ["TELLTALE_DB_URL"] = f"sqlite:///{_TELLTALE_DIR}/telltale.db"
os.environ["TELLTALE_ADMINS"] = "tt-admin"
os.environ["TELLTALE_PRIVATE_DATA"] = "true"
os.environ["TELLTALE_FLUSH_SECONDS"] = "600"  # the tests flush when they read

import pepdbagent
import pytest

os.environ.setdefault("BASE_URI", "http://localhost")

DB_CMD = (
    "docker run --rm -d -e POSTGRES_PASSWORD=docker -e POSTGRES_DB=pephub "
    "-p 5432:5432 postgres:16"
)


def _database_up() -> bool:
    address = (
        os.environ.get("POSTGRES_HOST") or "0.0.0.0",
        int(os.environ.get("POSTGRES_PORT") or 5432),
    )
    try:
        socket.create_connection(address, timeout=1).close()
    except OSError:
        return False
    return True


DATABASE_UP = _database_up()
if not DATABASE_UP:
    pepdbagent.PEPDatabaseAgent = mock.MagicMock()

needs_database = pytest.mark.skipif(
    not DATABASE_UP, reason=f"needs a database; start one with: {DB_CMD}"
)
