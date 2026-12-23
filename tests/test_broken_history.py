"""A version that cannot be rebuilt must be refused clearly, not with a 500.

pepdbagent 0.13.2 raises HistoryBrokenError for versions saved before its
history fix, because too little was recorded to replay them. Opening one used
to give a project with samples silently missing, and restoring it deleted the
rest. PEPhub has to turn that into a message a person can understand.

The database is replaced with a stand-in, so these run without one.
"""

from unittest import mock

import pytest
from fastapi.testclient import TestClient
from pepdbagent.exceptions import HistoryBrokenError
from pepdbagent.models import AnnotationModel

from pephub.dependencies import (
    get_db,
    get_namespace_access_list,
    get_project_annotation,
)
from pephub.main import app

BASE = "/api/v1/projects/databio/example"
TAG = {"tag": "default"}


def annotation():
    return AnnotationModel(
        namespace="databio",
        name="example",
        tag="default",
        is_private=False,
        description="",
        digest="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        last_update_date="2026-12-23 10:00:00.000000+00:00",
    )


@pytest.fixture
def agent():
    """A stand-in database whose stored history cannot be replayed."""
    fake = mock.MagicMock()
    fake.annotation.get.return_value.results = [annotation()]
    fake.project.get_project_from_history.side_effect = HistoryBrokenError(
        "the chain does not reach every sample"
    )
    fake.project.restore.side_effect = HistoryBrokenError(
        "the chain does not reach every sample"
    )
    app.dependency_overrides[get_db] = lambda: fake
    app.dependency_overrides[get_namespace_access_list] = lambda: ["databio"]
    app.dependency_overrides[get_project_annotation] = lambda: annotation()
    yield fake
    app.dependency_overrides.clear()


@pytest.fixture
def client(agent):
    return TestClient(app)


def test_opening_a_broken_version_is_refused_not_a_500(client):
    res = client.get(f"{BASE}/history/7", params=TAG)
    assert res.status_code == 422
    assert res.status_code != 500


def test_restoring_a_broken_version_is_refused_not_a_500(client):
    res = client.post(f"{BASE}/history/7/restore", params=TAG)
    assert res.status_code == 422
    assert res.status_code != 500


def test_the_message_says_what_happened_and_what_is_safe(client):
    """A person reading this must learn their project itself is fine."""
    detail = client.get(f"{BASE}/history/7", params=TAG).json()["detail"]
    assert "cannot be opened" in detail
    assert "current version of the project is unaffected" in detail
    # It must not read like the version is simply absent: it exists, and
    # telling someone it is "not found" would send them looking for it.
    assert "not found" not in detail.lower()
