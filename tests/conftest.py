"""Tests run with or without a database.

pephub.dependencies opens a database connection at import. Without a database
the connection is faked, and the tests that need a real one are skipped.
"""

import os
import socket
from unittest import mock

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
