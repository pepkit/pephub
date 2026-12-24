"""A schema from a user must not choose what the server opens."""

import io
import json
from unittest import mock

import pytest
import requests
import yaml
from fastapi import UploadFile

from pephub.helpers import load_user_yaml
from pephub.routers.eido import schema_safety
from pephub.routers.eido.eido import validate
from pephub.routers.eido.schema_safety import write_safe_schema

SCHEMA_URL = "https://pephub.example/api/v1/schemas/ns/{}/versions/1.0.0"
NEEDS_GENOME = {"properties": {"samples": {"items": {"required": ["genome"]}}}}


@pytest.fixture
def fetch(monkeypatch):
    """Stand in for the network, and record what the server asked for."""
    reply = mock.Mock(status_code=200, content=json.dumps(NEEDS_GENOME))
    fetch = mock.Mock(return_value=reply)
    monkeypatch.setattr(requests, "get", fetch)
    monkeypatch.setattr(schema_safety, "OWN_HOST", "pephub.example")
    return fetch


def saved(**schemas):
    """A database agent with these schemas saved under ns/."""
    agent = mock.Mock()
    agent.schema.get = lambda namespace, name, version: schemas[name]
    return agent


def run(path="x", agent=None, **schema):
    """Validate a one-sample project through the endpoint's function."""
    table = f"sample_name,path\nfrog_1,{path}\n".encode()
    form = {"schema": None, "schema_file": None, "schema_registry": None, **schema}
    return validate(
        pep_registry=None,
        pep_files=[UploadFile(io.BytesIO(table), filename="t.csv")],
        agent=agent or saved(),
        access_list=[],
        **form,
    )


@pytest.mark.parametrize(
    "url",
    [
        "{file}",
        "file://{file}",
        "http://localhost:8000/x.yaml",
        "http://169.254.169.254/latest",
        "https://schema.databio.org@localhost/x.yaml",
        "https://schema.databio.org:8080/x.yaml",
        "https://schema.databio.org.example/x.yaml",
        "https://pephub.example/api/v1/projects/ns/private",
    ],
)
def test_import_from_elsewhere_is_refused(url, tmp_path, fetch):
    file = tmp_path / "x.yaml"
    file.write_text(json.dumps(NEEDS_GENOME))
    schema = {"imports": [url.format(file=file)]}
    # directly, and through a saved schema that is itself allowed
    outer = {"imports": [SCHEMA_URL.format("inner")]}
    for form in (
        {"schema": json.dumps(schema)},
        {"schema": json.dumps(outer)},
        {"schema_registry": "ns/inner:1.0.0"},
    ):
        result = run(agent=saved(inner=schema), **form)
        assert (result["valid"], result["error_type"]) == (False, "Schema")
    fetch.assert_not_called()


def test_schema_file_cannot_be_a_path(tmp_path, fetch):
    file = tmp_path / "x.yaml"
    file.write_text(json.dumps(NEEDS_GENOME))
    upload = UploadFile(io.BytesIO(str(file).encode()), filename="s.yaml")
    with pytest.raises(Exception, match="YAML mapping"):
        run(schema_file=upload)


def test_answer_does_not_depend_on_the_servers_files(tmp_path, fetch):
    file = tmp_path / "reads.fastq"
    file.touch()
    lists = {"tangible": ["path"], "files": ["path"]}
    schema = {**lists, "properties": {"samples": {"items": lists}}}
    agent = saved(inner=schema)
    for form in (
        {"schema": json.dumps(schema)},
        {"schema": json.dumps({**schema, "imports": [SCHEMA_URL.format("inner")]})},
        {"schema_registry": "ns/inner:1.0.0"},
    ):
        for path in (file, tmp_path / "missing"):
            assert run(path, agent=agent, **form)["valid"] is True


def test_allowed_imports_are_enforced(fetch):
    agent = saved(inner=NEEDS_GENOME)
    schema = json.dumps({"imports": [SCHEMA_URL.format("inner")]})
    assert run(agent=agent, schema=schema)["valid"] is False
    fetch.assert_not_called()

    schema = json.dumps({"imports": ["http://schema.databio.org/pep/2.1.0.yaml"]})
    assert run(schema=schema)["valid"] is False
    fetch.assert_called_once_with(
        "https://schema.databio.org/pep/2.1.0.yaml", timeout=10, allow_redirects=False
    )


def test_schema_that_imports_itself_is_refused(tmp_path, fetch):
    schema = {"imports": [SCHEMA_URL.format("loop")]}
    with pytest.raises(ValueError, match="at most"):
        write_safe_schema(schema, str(tmp_path), saved(loop=schema))


def test_yaml_that_unfolds_into_too_much_is_refused():
    lines = ["a0: &a0 [x, x, x, x, x, x, x, x, x, x]"]
    for i in range(1, 10):
        lines.append(f"a{i}: &a{i} [{', '.join([f'*a{i - 1}'] * 10)}]")
    for text in ("\n".join(lines), "a: &a [*a]"):
        with pytest.raises(yaml.YAMLError, match="aliases"):
            load_user_yaml(text)

    shared = "base: &b {genome: hg38}\none: *b\ntwo: {<<: *b, assay: rna}"
    assert load_user_yaml(shared)["two"] == {"genome": "hg38", "assay": "rna"}
