# embedclient 1.4.0 (vendored). Do not edit this copy: edit the source and
# re-vendor with the source repo's scripts/vendor_embedclient.py.
"""Local mode: run the model in this process. Heavy imports happen only here, lazily."""

from __future__ import annotations

import os
import tempfile
import threading
from typing import Any

from ._errors import EmbedConfigError, EmbedInputError

#: Short registry names to the Hugging Face repo each library loads.
_MODEL_MAP = {
    "all-MiniLM-L6-v2": "sentence-transformers/all-MiniLM-L6-v2",
    "all-MiniLM-L12-v2": "sentence-transformers/all-MiniLM-L12-v2",
    "all-mpnet-base-v2": "sentence-transformers/all-mpnet-base-v2",
    "splade-pp-en-v1": "prithivida/Splade_PP_en_v1",
    "splade-pp-en-v2": "prithivida/Splade_PP_en_v2",
}

_CACHE: dict[tuple, Any] = {}
_LOCK = threading.Lock()


def _full_name(model: str) -> str:
    if model in _MODEL_MAP:
        return _MODEL_MAP[model]
    if "/" not in model and model.startswith("r2v-"):
        return f"databio/{model}"
    return model


def _missing(what: str, extra: str, error: ImportError) -> EmbedConfigError:
    return EmbedConfigError(f"local embedding needs {what}; install {extra} ({error})")


def load(kind: str, model: str, opts: dict | None = None) -> Any:
    """The model object, loaded once per process and distinct set of options.

    ``opts`` keys: ``engine`` (sparse: ``fastembed`` or ``sentence-transformers``),
    ``max_length`` (dense), ``threads``, ``cache_dir``, ``mem_arena``. Unset keys are not
    passed on, so each library keeps its own default.
    """
    opts = {k: v for k, v in (opts or {}).items() if v is not None}
    engine = opts.get("engine", "fastembed") if kind == "sparse" else None
    key = (kind, model, engine, tuple(sorted((k, str(v)) for k, v in opts.items())))
    cached = _CACHE.get(key)
    if cached is not None:
        return cached
    with _LOCK:
        cached = _CACHE.get(key)
        if cached is None:
            cached = _build(kind, model, engine, opts)
            _CACHE[key] = cached
    return cached


def _build(kind: str, model: str, engine: str | None, opts: dict) -> Any:
    name = _full_name(model)
    if kind == "region":
        try:
            from geniml.region2vec.main import Region2VecExModel
        except ImportError as e:
            raise _missing("geniml and torch", "geniml[ml]", e) from e
        return Region2VecExModel(name)
    if engine == "sentence-transformers":
        try:
            from sentence_transformers import SparseEncoder
        except ImportError as e:
            raise _missing("sentence-transformers", "sentence-transformers", e) from e
        # The caller names the repo (for example "naver/splade-v3"): no mapping here.
        return SparseEncoder(model)
    if engine not in (None, "fastembed"):
        raise EmbedConfigError(
            "local_engine must be 'fastembed' or 'sentence-transformers'"
        )
    try:
        from fastembed import SparseTextEmbedding, TextEmbedding
    except ImportError as e:
        raise _missing("fastembed", "fastembed", e) from e
    kw = {k: opts[k] for k in ("threads", "cache_dir") if k in opts}
    if "mem_arena" in opts:
        kw["enable_cpu_mem_arena"] = opts["mem_arena"]
    if kind == "dense":
        if "max_length" in opts:
            kw["max_length"] = opts["max_length"]
        return TextEmbedding(model_name=name, **kw)
    return SparseTextEmbedding(model_name=name, **kw)


def embed_dense(
    model: str,
    texts: list[str],
    opts: dict | None = None,
    batch_size: int | None = None,
) -> list[list[float]]:
    m = load("dense", model, opts)
    kw = {"batch_size": batch_size} if batch_size else {}
    return [[float(x) for x in v] for v in m.embed(texts, **kw)]


def _pairs(indices: Any, values: Any) -> tuple[list[int], list[float]]:
    pairs = sorted((int(i), float(v)) for i, v in zip(indices, values) if v != 0)
    return [i for i, _ in pairs], [v for _, v in pairs]


def embed_sparse(
    model: str,
    texts: list[str],
    opts: dict | None = None,
    batch_size: int | None = None,
) -> list[tuple[list[int], list[float]]]:
    m = load("sparse", model, opts)
    kw = {"batch_size": batch_size} if batch_size else {}
    if (opts or {}).get("engine") == "sentence-transformers":
        out = m.encode(texts, **kw)
        if getattr(out, "is_sparse", False):
            out = out.coalesce()
            rows: list[tuple[list[int], list[float]]] = []
            idx, vals = out.indices(), out.values()
            per_row: list[list[tuple[int, float]]] = [[] for _ in texts]
            for r, c, v in zip(idx[0].tolist(), idx[1].tolist(), vals.tolist()):
                per_row[r].append((c, v))
            for row in per_row:
                rows.append(_pairs([c for c, _ in row], [v for _, v in row]))
            return rows
        return [_pairs(range(len(r)), r) for r in out.tolist()]
    return [_pairs(sv.indices, sv.values) for sv in m.embed(texts, **kw)]


def embed_bed(model: str, bed: Any, pooling: str, opts: dict | None = None) -> Any:
    """One mean vector (``list[float]``) or one vector per region (``list[list[float]]``).

    ``bed`` is the file's bytes or a gtars ``RegionSet``. The mean is numpy's
    float32 mean of the region vectors, which is what geniml's BED2Vec returns;
    the vectors stay one numpy array (400 bytes a region) until then.
    """
    m = load("region", model, opts)
    try:
        import numpy as np
        from gtars.models import RegionSet
    except ImportError as e:
        raise _missing("gtars", "gtars", e) from e
    if isinstance(bed, (bytes, bytearray, memoryview)):
        with tempfile.TemporaryDirectory() as tmp:
            # gtars reads a file as gzip by its name
            gz = bytes(bed[:2]) == b"\x1f\x8b"
            path = os.path.join(tmp, "upload.bed.gz" if gz else "upload.bed")
            with open(path, "wb") as f:
                f.write(bed)
            try:
                regions = RegionSet(path)
            except Exception as e:  # gtars raises RuntimeError
                text = str(e)
                if "0 regions found" in text:  # gtars names the temporary file here
                    raise EmbedInputError("the BED file holds no regions") from e
                raise EmbedInputError(
                    f"could not parse the BED file: {text.replace(path, 'the file')}"
                ) from e
            vectors = np.asarray(m.encode(regions), dtype=np.float32)
    else:
        vectors = np.asarray(m.encode(bed), dtype=np.float32)
    if not len(vectors):
        raise EmbedInputError("the BED file holds no regions")
    if pooling == "none":
        return vectors.tolist()
    return np.mean(vectors, axis=0).tolist()
