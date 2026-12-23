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
STORED_VERSION = "2026-12-23 10:00:00.000000+00:00"
CONFIG = "pep_version: 2.1.0\nname: example\n"
SAMPLES = [{"sample_name": "frog_1"}]


def annotation(**overrides):
    fields = {
        "namespace": "databio",
        "name": "example",
        "tag": "default",
        "is_private": False,
        "description": "",
        "digest": STORED_DIGEST,
        "last_update_date": STORED_VERSION,
    }
    fields.update(overrides)
    return AnnotationModel(**fields)


@pytest.fixture
def agent():
    """A stand-in database that holds one project, at STORED_VERSION."""
    fake = mock.MagicMock()
    fake.annotation.get.return_value.results = [annotation()]
    app.dependency_overrides[get_db] = lambda: fake
    app.dependency_overrides[get_namespace_access_list] = lambda: ["databio"]
    app.dependency_overrides[get_project_annotation] = lambda: annotation()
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
    res = save(client, base_version=STORED_VERSION)
    assert res.status_code == 202
    assert agent.project.update.call_count == 1
    assert res.json()["version"] == STORED_VERSION


def test_save_from_an_older_version_is_refused(client, agent, verify):
    res = save(client, base_version="2026-12-23 09:00:00.000000+00:00")
    assert res.status_code == 409
    assert "changed since you opened it" in res.json()["detail"]
    # nothing was written, and the save was stopped before any other work
    assert agent.project.update.call_count == 0
    assert verify.call_count == 0


def test_save_without_a_version_still_works(client, agent):
    """Older clients and API users that send no version are not blocked."""
    res = save(client)
    assert res.status_code == 202
    assert agent.project.update.call_count == 1


def test_base_version_is_not_written_to_the_project(client, agent):
    save(client, base_version=STORED_VERSION)
    update_dict = agent.project.update.call_args.kwargs["update_dict"]
    assert "base_version" not in update_dict


def test_the_guard_does_not_compare_the_digest(client, agent):
    """pepdbagent leaves the digest alone when a project is updated, so a guard
    built on the digest would never fire. Saving an edit the project has moved
    past must be refused even when its digest is unchanged."""
    agent.annotation.get.return_value.results = [
        annotation(last_update_date="2026-12-23 11:00:00.000000+00:00")
    ]
    res = save(client, base_version=STORED_VERSION)
    assert res.status_code == 409
    assert agent.project.update.call_count == 0
    # and the stale editor is not let through by sending the digest instead
    res = save(client, base_version=STORED_DIGEST)
    assert res.status_code == 409
