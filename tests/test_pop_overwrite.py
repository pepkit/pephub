"""Uploading over an existing POP must leave it a POP.

The database is replaced with a stand-in, so these run without one.
"""

from unittest import mock

import pytest
from fastapi.testclient import TestClient
from pepdbagent.exceptions import ProjectNotFoundError
from pepdbagent.models import AnnotationModel

from pephub.dependencies import get_db, get_namespace_access_list
from pephub.main import app

URL = "/api/v1/namespaces/databio/projects/json"


def body(**overrides):
    request = {
        "pep_dict": {
            "config": {"pep_version": "2.1.0", "name": "example"},
            "samples": [{"sample_name": "frog_1"}],
        },
        "overwrite": True,
    }
    request.update(overrides)
    return request


def stored(pop):
    return AnnotationModel(
        namespace="databio",
        name="example",
        tag="default",
        is_private=False,
        description="",
        pop=pop,
    )


@pytest.fixture
def agent():
    fake = mock.MagicMock()
    app.dependency_overrides[get_db] = lambda: fake
    app.dependency_overrides[get_namespace_access_list] = lambda: ["databio"]
    yield fake
    app.dependency_overrides.clear()


@pytest.fixture
def client(agent):
    return TestClient(app)


def created_with(agent):
    assert agent.project.create.call_count == 1
    return agent.project.create.call_args.kwargs


def test_overwriting_a_pop_keeps_it_a_pop(client, agent):
    agent.annotation.get.return_value.results = [stored(True)]
    res = client.post(URL, json=body())
    assert res.status_code == 202
    assert created_with(agent)["pop"] is True


def test_overwriting_an_ordinary_pep_leaves_it_ordinary(client, agent):
    agent.annotation.get.return_value.results = [stored(False)]
    res = client.post(URL, json=body())
    assert res.status_code == 202
    assert created_with(agent)["pop"] is False


def test_an_explicit_flag_wins_over_the_stored_one(client, agent):
    agent.annotation.get.return_value.results = [stored(True)]
    res = client.post(URL, json=body(pop=False))
    assert res.status_code == 202
    assert created_with(agent)["pop"] is False
    # and nothing was looked up, because nothing had to be
    assert agent.annotation.get.call_count == 0


def test_a_new_project_is_not_a_pop(client, agent):
    agent.annotation.get.side_effect = ProjectNotFoundError("nope")
    res = client.post(URL, json=body())
    assert res.status_code == 202
    assert created_with(agent)["pop"] is False


def test_the_stored_flag_is_looked_up_lowercase(client, agent):
    """Namespaces and names are stored lowercase, so a POP uploaded under a
    name with capitals must still be found."""
    agent.annotation.get.return_value.results = [stored(True)]
    res = client.post(URL, json=body(name="MyPop"))
    assert res.status_code == 202
    namespace, name, tag = agent.annotation.get.call_args.args[:3]
    assert (namespace, name) == ("databio", "mypop")
    assert tag == "default"
    assert created_with(agent)["pop"] is True
