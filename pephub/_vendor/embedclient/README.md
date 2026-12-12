# embedclient

One class, `EmbedClient`, that turns text into vectors (dense or sparse) and BED
files into one vector. It calls a service that speaks the Hugging Face Text
Embeddings Inference (TEI) API for text and a small region API for BED files, or
it computes the vectors in your process ("local mode"). Remote mode needs only
`httpx`. Local mode imports `fastembed` (text), `sentence-transformers` (one
sparse engine) or `geniml` and `gtars` (regions) when first used, never before.

This folder is a vendored copy. Do not edit it in your project: edit the source
and copy it again (see "Re-vendoring").

## Configure

Nothing is read at import time. `EmbedClient.from_env(model, kind=...)` reads:

| Variable | Meaning |
|---|---|
| `EMBEDDING_URL` | Service root, for example `https://embed.example.org`. The model's path is added: `<root>/tei/<model>` (dense, sparse) or `<root>/r2v/<model>` (region). |
| `EMBEDDING_DENSE_URL`, `EMBEDDING_SPARSE_URL`, `EMBEDDING_REGION_URL` | Optional full base URL of one model's routes (for example a single-model TEI server). Wins over the root for that kind. |
| `EMBEDDING_API_KEY` | Bearer key. Required in remote mode. |
| `EMBEDDING_TIMEOUT` | Seconds one batch request may take, retry waits included. Default 60. |
| `EMBEDDING_QUERY_TIMEOUT` | Seconds one query (`embed_query`) may take. Default 5, never more than the batch timeout. |
| `EMBEDDING_MODE` | `remote` (default) or `local`. |

Empty values count as unset. A missing URL or key in remote mode raises
`EmbedConfigError` when the client is built, and the message names the variable.
Keyword arguments to `from_env` (any constructor argument) win over the
environment. Without the environment, pass `root=` or `url=` and `api_key=`
yourself. An explicit `api_key=""` means "send no key".

## Use

```python
from myproject._vendor.embedclient import EmbedClient

client = EmbedClient.from_env("all-MiniLM-L6-v2", expected_dim=384)
client.check()  # at startup: raises if the server is not what you expect
vectors = client.embed(["a", "b"])  # list[list[float]], same order as the input
query = client.embed_query("hi")  # list[float], 5 s budget

sparse = EmbedClient.from_env("splade-pp-en-v2", kind="sparse").embed_sparse(["a"])
region = EmbedClient.from_env("r2v-encode-hg38", kind="region")
vector = region.embed_bed(open("x.bed", "rb").read())  # or a path; plain or gzip
```

Signatures:

```python
EmbedClient(model, *, kind="dense", url=None, root=None, api_key=None, timeout=None,
            query_timeout=None, mode=None, expected_dim=None, max_input_length=256,
            local_engine=None, max_length=None, batch_size=None, threads=None, cache_dir=None)
EmbedClient.from_env(model, *, kind="dense", **overrides)
client.check() -> ServerInfo        # model, dim, dtype, max_client_batch_size, max_input_length, raw
client.embed(texts) -> list[list[float]]
client.embed_query(text) -> list[float]
client.embed_sparse(texts) -> list[SparseVector]    # .indices (ascending), .values
client.embed_bed(bed, *, pooling="mean") -> list[float]   # "none": one vector per region
client.describe() -> str            # for logs; never the key
client.close()
client.base_url, client.stored_name
```

`stored_name` is the label to store next to vectors: `fastembed:<model>` for
text, in remote and local mode alike (the service runs the same weights), and
`r2v:<model>` for regions.

The client is synchronous. From async code use `await asyncio.to_thread(client.embed_query, text)`.
It is thread-safe. One HTTP client per process and `(base URL, key)` is shared by
all instances, with at most 4 connections.

### What it does for you

- Splits `embed` and `embed_sparse` into requests of at most 64 texts (or the key's
  own limit), keeps the order, and returns `[]` for no texts without a request.
- Gives every call a time budget and retries only while it fits: on 503, on a
  failed connect, once on a broken keep-alive connection, and on a per-minute 429
  (it sleeps for `Retry-After`).
- Remembers a rejected key (401/403) and a wrong route (404): later calls raise at
  once, without a request, until the process restarts or `reset_connections()`.
- `check()` refuses a server that serves another model, another vector size
  (`expected_dim`), a dtype other than float32, or a dense model that truncates
  at another length than `max_input_length` (`None` skips that check). The first
  embed runs the same check, and a vector size that changes later is refused.

### Local mode

`mode="local"` (or `EMBEDDING_MODE=local`) runs the model in your process. Options
that reproduce an existing setup exactly (unset means the library's own default):
`max_length` and `threads` and `cache_dir` (fastembed), `batch_size` (per call),
and for sparse models `local_engine="fastembed"` (default) or
`"sentence-transformers"` (then `model` is the full repository name). The two
sparse engines do not give identical vectors; pick the one your index was built with.

## Errors

All derive from `EmbedError`.

| Class | When | What to do |
|---|---|---|
| `EmbedConfigError` | No URL or key, a rejected key (401/403), a wrong model route (404). Remembered. | Fix the configuration; do not retry. |
| `EmbedModelMismatch` (is an `EmbedConfigError`) | `check()` or the first embed found another model, vector size, dtype or truncation. | Fix the configuration or the index; do not retry. |
| `EmbedInputError` | The server refused this input (400, 413, 422), or the BED file is empty or unreadable. | Skip or fix that input; never requeue it forever. |
| `EmbedUnavailable` | Server down, timed out, busy, rate limited past the budget, or a broken answer. `.retry_after` is set when the server said. | Retry later, or degrade. |
| `EmbedQuotaExceeded` (is an `EmbedUnavailable`) | The key's daily quota is used up. `.reset_seconds` says when it resets. | Stop until the reset; never worth sleeping inside a call. |

Error messages name the URL and the reason, never the key.

## Re-vendoring

The source lives in the repository that owns this folder (`client/embedclient/`). From
a checkout of it:

```bash
uv run python scripts/vendor_embedclient.py vendor <dir>   # writes <dir>/embedclient/ and <dir>/_VENDORED.json
uv run python scripts/vendor_embedclient.py check <dir>    # exit 1 if hand-edited or older than the source
uv run python scripts/vendor_embedclient.py check-all      # every copy listed in client/CONSUMERS.txt
```

`_VENDORED.json` records the version, the source commit and a sha256 of the
files. Exclude the `_vendor/` directory from ruff (check and format) in your
project, so reformatting never edits the copy. To change the client, change the
source, bump `__version__` and the first line of every file, and re-vendor.
Never fix a bug in a copy.

## Tests

The source repository tests this folder; consumers test their own adapters. In a
test, point the client at a fake with `httpx.MockTransport`: set
`embedclient._client._TRANSPORT`, `_sleep` and `_monotonic`, and call
`embedclient.reset_connections()` between tests.
