"""A save from a stale editor must not overwrite newer work.

The database is replaced with a stand-in, so these run without one.
"""

from unittest import mock

import pytest
from fastapi.testclient import TestClient
from pepdbagent.models import AnnotationModel

from pephub.dependencies import (
    get_db,
    get_namespace_access_list,
    get_project_annotation,
)
from pephub.main import app

URL = "/api/v1/projects/databio/example?tag=default"
STORED_DIGEST = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
CONFIG = "pep_version: 2.1.0\nname: example\n"
SAMPLES = [{"sample_name": "frog_1"}]


@pytest.fixture
def agent():
    """A stand-in database that holds one project, at STORED_DIGEST."""
    fake = mock.MagicMock()
    fake.annotation.get.return_value.results = [
        AnnotationModel(
            namespace="databio",
            name="example",
            tag="default",
            is_private=False,
            description="",
            digest=STORED_DIGEST,
        )
    ]
    app.dependency_overrides[get_db] = lambda: fake
    app.dependency_overrides[get_namespace_access_list] = lambda: ["databio"]
    app.dependency_overrides[get_project_annotation] = lambda: AnnotationModel(
        namespace="databio",
        name="example",
        tag="default",
        is_private=False,
        description="",
        digest=STORED_DIGEST,
    )
    yield fake
    app.dependency_overrides.clear()


@pytest.fixture
def verify(monkeypatch):
    """Stand in for the PEP validation, which needs a schema from the database."""
    checked = mock.MagicMock()
    checked.return_value.name = "example"
    monkeypatch.setattr("pephub.routers.api.v1.project.verify_updated_project", checked)
    return checked


@pytest.fixture
def client(agent, verify):
    return TestClient(app)


def save(client, **extra):
    body = {"sample_table": SAMPLES, "project_config_yaml": CONFIG}
    body.update(extra)
    return client.patch(URL, json=body)


def test_save_from_the_current_version_goes_through(client, agent):
    res = save(client, base_digest=STORED_DIGEST)
    assert res.status_code == 202
    assert agent.project.update.call_count == 1
    assert res.json()["digest"] == STORED_DIGEST


def test_save_from_an_older_version_is_refused(client, agent, verify):
    res = save(client, base_digest="an-older-digest")
    assert res.status_code == 409
    assert "changed since you opened it" in res.json()["detail"]
    # nothing was written, and the save was stopped before any other work
    assert agent.project.update.call_count == 0
    assert verify.call_count == 0


def test_save_without_a_digest_still_works(client, agent):
    """Older clients and API users that send no digest are not blocked."""
    res = save(client)
    assert res.status_code == 202
    assert agent.project.update.call_count == 1


def test_base_digest_is_not_written_to_the_project(client, agent):
    save(client, base_digest=STORED_DIGEST)
    update_dict = agent.project.update.call_args.kwargs["update_dict"]
    assert "base_digest" not in update_dict
