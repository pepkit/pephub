"""
The pephub adapter over the vendored EmbedClient: error mapping, the startup checks
that make sure the vectors match the Qdrant index, and local vectors that match
what pephub computed before. No network or database needed.
"""

import os
import subprocess
import sys
from unittest import mock

import httpx
import pytest
from qdrant_client.models import SparseVector

from pephub._vendor import embedclient
from pephub._vendor.embedclient import _client
from pephub.embedding import (
    EmbedEncoder,
    EncoderConfigError,
    EncoderInputError,
    EncoderModelMismatch,
    EncoderUnavailable,
)

# one TEI base URL per model
DENSE_URL = "http://embed.test/tei/all-MiniLM-L6-v2"
SPARSE_URL = "http://embed.test/tei/splade-pp-en-v2"
DENSE_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
SPARSE_MODEL = "prithivida/Splade_PP_en_v2"
DENSE = [0.1, 0.2, 0.3]
SPARSE = [{"index": 5, "value": 0.7}, {"index": 42, "value": 1.3}]

# GET /info replies, as TEI 1.9 sends them
INFO = {
    "/tei/all-MiniLM-L6-v2/info": {
        "model_id": DENSE_MODEL,
        "served_model_name": "all-MiniLM-L6-v2",
        "model_dtype": "float32",
        "model_type": {"embedding": {"pooling": "mean"}},
        "max_input_length": 512,
    },
    "/tei/splade-pp-en-v2/info": {
        "model_id": SPARSE_MODEL,
        "served_model_name": "splade-pp-en-v2",
        "model_dtype": "float32",
        "model_type": {"embedding": {"pooling": "splade"}},
        "max_input_length": 512,
    },
}


def fake_tei(seen, info=INFO):
    def handler(request):
        seen.append(request)
        path = request.url.path
        if path in info:
            return httpx.Response(200, json=info[path])
        if path == "/tei/all-MiniLM-L6-v2/embed":
            return httpx.Response(200, json=[DENSE])
        if path == "/tei/splade-pp-en-v2/embed_sparse":
            return httpx.Response(200, json=[SPARSE])
        return httpx.Response(404)

    return handler


@pytest.fixture(autouse=True)
def clean_client(monkeypatch):
    for name in list(os.environ):
        if name.startswith("EMBEDDING_"):
            monkeypatch.delenv(name)
    monkeypatch.setattr(_client, "_sleep", lambda s: None)
    embedclient.reset_connections()
    yield
    monkeypatch.setattr(_client, "_TRANSPORT", None)
    embedclient.reset_connections()


def make(handler):
    _client._TRANSPORT = httpx.MockTransport(handler)
    return EmbedEncoder(
        dense_model=DENSE_MODEL,
        sparse_model=SPARSE_MODEL,
        mode="remote",
        dense_url=DENSE_URL,
        sparse_url=SPARSE_URL,
        api_key="ems_test",
    )


def test_embed_dense_and_sparse():
    seen = []
    enc = make(fake_tei(seen))
    assert enc.has_sparse
    assert enc.embed_dense("lung cancer") == DENSE
    assert enc.embed_sparse("lung cancer") == SparseVector(
        indices=[5, 42], values=[0.7, 1.3]
    )
    assert all(r.headers["authorization"] == "Bearer ems_test" for r in seen)


def test_no_sparse_url_means_no_sparse():
    _client._TRANSPORT = httpx.MockTransport(fake_tei([]))
    enc = EmbedEncoder(DENSE_MODEL, SPARSE_MODEL, "remote", DENSE_URL, api_key="k")
    assert not enc.has_sparse
    assert enc.embed_sparse("q") is None


def reply(status, body=b""):
    return lambda request: httpx.Response(status, content=body)


def refuse(request):
    raise httpx.ConnectError("refused", request=request)


@pytest.mark.parametrize(
    "handler, error",
    [
        (reply(401), EncoderConfigError),
        (reply(400, b'{"error": "empty"}'), EncoderInputError),
        (reply(413), EncoderInputError),
        (reply(500), EncoderUnavailable),
        (refuse, EncoderUnavailable),
    ],
)
def test_dense_errors(handler, error):
    with pytest.raises(error):
        make(handler).embed_dense("q")


def test_check_passes():
    make(fake_tei([])).check()


def test_check_unreachable_is_unavailable():
    with pytest.raises(EncoderUnavailable):
        make(refuse).check()


@pytest.mark.parametrize(
    "path, change",
    [
        ("/tei/all-MiniLM-L6-v2/info", {"model_id": "x", "served_model_name": "x"}),
        (
            "/tei/splade-pp-en-v2/info",
            {"model_type": {"embedding": {"pooling": "cls"}}},
        ),
    ],
)
def test_check_rejects_wrong_model(path, change):
    info = dict(INFO)
    info[path] = dict(INFO[path], **change)
    with pytest.raises(EncoderModelMismatch) as e:
        make(fake_tei([], info)).check()
    assert isinstance(e.value, EncoderConfigError)


def test_check_warns_once_on_int8_and_short_truncation(caplog):
    info = dict(INFO)
    info["/tei/splade-pp-en-v2/info"] = dict(
        INFO["/tei/splade-pp-en-v2/info"], model_dtype="int8"
    )
    info["/tei/all-MiniLM-L6-v2/info"] = dict(
        INFO["/tei/all-MiniLM-L6-v2/info"], max_input_length=256
    )
    with caplog.at_level("WARNING", logger="pephub"):
        make(fake_tei([], info)).check()
    assert len(caplog.records) == 1
    assert "int8" in caplog.text and "256" in caplog.text


def test_check_is_quiet_when_server_matches(caplog):
    with caplog.at_level("WARNING", logger="pephub"):
        make(fake_tei([])).check()
    assert not caplog.records


def test_timeout_env(monkeypatch):
    monkeypatch.setenv("EMBEDDING_TIMEOUT", "7")
    monkeypatch.setenv("EMBEDDING_QUERY_TIMEOUT", "3")
    enc = make(fake_tei([]))
    assert (enc._dense.timeout, enc._dense.query_timeout) == (7, 3)


def local_models_available():
    try:
        from fastembed.embedding import TextEmbedding
        from sentence_transformers import SparseEncoder

        TextEmbedding(model_name=DENSE_MODEL, max_length=512)
        SparseEncoder(SPARSE_MODEL)
    except Exception:
        return False
    return True


@pytest.mark.skipif(not local_models_available(), reason="local models not available")
def test_local_vectors_match_the_old_local_encoder():
    """The vectors pephub's old LocalEncoder made, computed here the old way."""
    from fastembed.embedding import TextEmbedding
    from sentence_transformers import SparseEncoder

    text = "lung cancer RNA-seq samples"
    old_dense = list(
        list(TextEmbedding(model_name=DENSE_MODEL, max_length=512).embed(text))[0]
    )
    old_sparse = SparseEncoder(SPARSE_MODEL).encode(text).coalesce()
    old = dict(zip(old_sparse.indices().tolist()[0], old_sparse.values().tolist()))

    enc = EmbedEncoder(DENSE_MODEL, SPARSE_MODEL, mode="local")
    enc.check()
    assert enc.has_sparse
    assert enc.embed_dense(text) == pytest.approx(
        [float(x) for x in old_dense], abs=1e-6
    )
    new = enc.embed_sparse(text)
    assert dict(zip(new.indices, new.values)) == pytest.approx(
        {i: v for i, v in old.items() if v != 0}, abs=1e-6
    )


@pytest.fixture(scope="module")
def deps():
    with mock.patch("pepdbagent.PEPDatabaseAgent"):
        import pephub.dependencies as d
    return d


class FakeEncoder:
    def __init__(self, dim=3, has_sparse=True, down=False):
        self.dim, self.has_sparse, self.down = dim, has_sparse, down

    def check(self):
        if self.down:
            raise EncoderUnavailable("unreachable")

    def embed_dense(self, text):
        return [0.0] * self.dim

    def describe(self):
        return "fake"


def fake_qdrant(size=3, sparse=True):
    q = mock.MagicMock()
    params = q.get_collection.return_value.config.params
    params.vectors = {"dense": mock.Mock(size=size)}
    params.sparse_vectors = {"sparse": mock.Mock()} if sparse else None
    return q


@pytest.mark.parametrize(
    "encoder, qdrant",
    [
        (FakeEncoder(dim=4), fake_qdrant()),
        (FakeEncoder(has_sparse=True), fake_qdrant(sparse=False)),
        (FakeEncoder(has_sparse=False), fake_qdrant(sparse=True)),
    ],
)
def test_build_encoder_rejects_mismatch(deps, monkeypatch, encoder, qdrant):
    monkeypatch.setattr(deps, "initialize_encoder", lambda: encoder)
    with pytest.raises(EncoderConfigError):
        deps.build_encoder(qdrant)


def test_build_encoder(deps, monkeypatch):
    assert deps.build_encoder(None) is None
    for enc in [FakeEncoder(), FakeEncoder(down=True)]:
        monkeypatch.setattr(deps, "initialize_encoder", lambda: enc)
        assert deps.build_encoder(fake_qdrant()) is enc


def test_remote_mode_does_not_import_ml_libs():
    # a fresh interpreter, so imports from other tests don't count
    code = """
import sys
from unittest import mock
with mock.patch("pepdbagent.PEPDatabaseAgent"):
    import pephub.dependencies as d
d.initialize_encoder()
loaded = [m for m in ("sentence_transformers", "torch") if m in sys.modules]
assert not loaded, loaded
"""
    env = dict(
        os.environ,
        EMBEDDING_MODE="remote",
        EMBEDDING_DENSE_URL=DENSE_URL,
        EMBEDDING_API_KEY="k",
        QDRANT_ENABLED="false",
    )
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=root, env=env, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
