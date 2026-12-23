"""Forking must honour the Private switch, the description, and the defaults.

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
from pephub.helpers import jwt_encode_user_data
from pephub.main import app

SOURCE = "/api/v1/projects/databio/example/forks"
# Reading a private project needs a signed-in member of its namespace.
MEMBER = {
    "Authorization": f"Bearer {jwt_encode_user_data({'login': 'databio', 'id': 1, 'orgs': []})}"
}


@pytest.fixture
def agent():
    """A stand-in database whose fork() call we can inspect."""
    fake = mock.MagicMock()
    app.dependency_overrides[get_db] = lambda: fake
    app.dependency_overrides[get_namespace_access_list] = lambda: ["forker"]
    yield fake
    app.dependency_overrides.clear()


def set_source(**overrides):
    """The project being forked: public, with a description, unless told otherwise."""
    fields = {
        "namespace": "databio",
        "name": "example",
        "tag": "default",
        "is_private": False,
        "description": "the original description",
    }
    fields.update(overrides)
    annotation = AnnotationModel(**fields)
    app.dependency_overrides[get_project_annotation] = lambda: annotation
    return annotation


@pytest.fixture
def client(agent):
    return TestClient(app)


def fork_call(agent):
    """The keyword arguments the fork reached the database with."""
    assert agent.project.fork.call_count == 1
    return agent.project.fork.call_args.kwargs


def test_private_fork_of_a_public_project_is_private(client, agent):
    set_source()
    res = client.post(
        SOURCE,
        json={
            "fork_to": "forker",
            "fork_name": "example",
            "fork_tag": "default",
            "is_private": True,
        },
    )
    assert res.status_code == 202
    assert fork_call(agent)["private"] is True


def test_public_fork_stays_public(client, agent):
    set_source()
    res = client.post(
        SOURCE,
        json={"fork_to": "forker", "fork_name": "example", "is_private": False},
    )
    assert res.status_code == 202
    assert fork_call(agent)["private"] is False


def test_fork_of_a_private_project_stays_private(client, agent):
    """Nobody can publish someone else's private project by forking it."""
    set_source(is_private=True)
    res = client.post(
        SOURCE,
        json={"fork_to": "forker", "fork_name": "example", "is_private": False},
        headers=MEMBER,
    )
    assert res.status_code == 202
    assert fork_call(agent)["private"] is True


def test_a_forced_private_fork_says_so(client, agent):
    """Asking for public and getting private must be reported, not silent."""
    set_source(is_private=True)
    res = client.post(
        SOURCE,
        json={"fork_to": "forker", "fork_name": "example", "is_private": False},
        headers=MEMBER,
    )
    body = res.json()
    assert body["is_private"] is True
    assert body["forced_private"] is True
    assert "private" in body["message"]


def test_an_ordinary_fork_is_not_reported_as_forced(client, agent):
    """A fork that got the privacy it asked for must not claim it was overridden."""
    set_source()
    res = client.post(
        SOURCE,
        json={"fork_to": "forker", "fork_name": "example", "is_private": True},
        headers=MEMBER,
    )
    body = res.json()
    assert body["is_private"] is True
    assert body["forced_private"] is False


def test_description_from_the_request_body_is_used(client, agent):
    set_source()
    res = client.post(
        SOURCE,
        json={
            "fork_to": "forker",
            "fork_name": "example",
            "fork_description": "my own description",
        },
    )
    assert res.status_code == 202
    assert fork_call(agent)["description"] == "my own description"


def test_description_falls_back_to_the_original(client, agent):
    set_source()
    res = client.post(SOURCE, json={"fork_to": "forker", "fork_name": "example"})
    assert res.status_code == 202
    assert fork_call(agent)["description"] == "the original description"


def test_missing_name_and_tag_fall_back_to_the_original(client, agent):
    set_source()
    res = client.post(SOURCE, json={"fork_to": "forker"})
    assert res.status_code == 202
    call = fork_call(agent)
    assert call["fork_name"] == "example"
    assert call["fork_tag"] == "default"
    assert res.json()["registry_path"] == "forker/example:default"


def test_name_and_tag_are_stored_lowercase(client, agent):
    set_source()
    res = client.post(
        SOURCE,
        json={"fork_to": "forker", "fork_name": "MyFork", "fork_tag": "V2"},
    )
    assert res.status_code == 202
    call = fork_call(agent)
    assert call["fork_name"] == "myfork"
    assert call["fork_tag"] == "v2"
    assert res.json()["registry_path"] == "forker/myfork:v2"


def test_the_private_query_parameter_still_works(client, agent):
    """0.18.0 clients asked for a private fork with a query parameter."""
    set_source()
    res = client.post(
        f"{SOURCE}?private=true",
        json={"fork_to": "forker", "fork_name": "example"},
    )
    assert res.status_code == 202
    assert fork_call(agent)["private"] is True


def test_the_body_wins_over_the_query_parameter(client, agent):
    set_source()
    res = client.post(
        f"{SOURCE}?private=false&description=from+the+query",
        json={
            "fork_to": "forker",
            "fork_name": "example",
            "is_private": True,
            "fork_description": "from the body",
        },
    )
    assert res.status_code == 202
    call = fork_call(agent)
    assert call["private"] is True
    assert call["description"] == "from the body"


def test_an_anonymous_caller_cannot_fork(client, agent):
    """Writing to a namespace needs a session, so use the real access list."""
    set_source()
    app.dependency_overrides.pop(get_namespace_access_list)
    res = client.post(SOURCE, json={"fork_to": "forker", "fork_name": "example"})
    assert res.status_code == 401
    assert agent.project.fork.call_count == 0


def test_a_private_project_cannot_be_read_through_a_fork(client, agent):
    """Forking copies the project, so a caller who may not read it may not fork it."""
    set_source(is_private=True)
    outsider = {
        "Authorization": f"Bearer {jwt_encode_user_data({'login': 'forker', 'id': 2, 'orgs': []})}"
    }
    res = client.post(
        SOURCE,
        json={"fork_to": "forker", "fork_name": "example"},
        headers=outsider,
    )
    assert res.status_code == 404
    assert agent.project.fork.call_count == 0
