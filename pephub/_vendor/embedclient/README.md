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
| `EMBEDDING_TIMEOUT` | Seconds one batch request may take, retry waits included; the first request to a server also checks it inside this time. Default 60. |
| `EMBEDDING_QUERY_TIMEOUT` | Seconds one query (`embed_query`, `embed_sparse_query`) may take, retries and the server's first check included. Default 5, never more than the batch timeout. `embed_bed(query=True)` gives a server that has not answered yet this long to answer first. |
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

sparse = EmbedClient.from_env("splade-pp-en-v2", kind="sparse")
vectors = sparse.embed_sparse(["a"])  # list[SparseVector]
query = sparse.embed_sparse_query("hi")  # SparseVector, 5 s budget
region = EmbedClient.from_env("r2v-encode-hg38", kind="region")
vector = region.embed_bed(open("x.bed", "rb").read())  # or a path; plain or gzip
vector = region.embed_bed("x.bed", query=True)  # a user is waiting: see below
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
client.embed_sparse_query(text) -> SparseVector
client.embed_bed(bed, *, pooling="mean", query=False) -> list[float]   # "none": one vector per region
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
- Checks the server (`/info`) on the first call that needs it, inside that call's
  budget (at most 10 s of it). A call that finds another one checking the same
  server waits for it only within its own budget. So while a server is down, no
  call waits much longer than its budget, and calls never queue one behind
  another. A query (`embed_query`, `embed_sparse_query`) gives up after about
  `query_timeout` in all (httpx times the connect and each read separately, so a
  slow connect followed by a slow answer can run a few seconds over). `embed_bed(query=True)`, for a BED file a user is waiting on, gives that
  first check only `query_timeout`; the file itself still gets `timeout`.
- Remembers a rejected key (401/403) and a wrong route (404) for a minute: calls in
  that minute raise at once, without a request; the first call after it asks the
  server again, so a proxy's passing 404 or 403 during a redeploy heals by itself.
- `check()` refuses a server that serves another model, another vector size
  (`expected_dim`), a dtype other than float32, or a dense model that truncates
  at another length than `max_input_length` (`None` skips that check); a region
  server must report `api_version` 1 (or none). The first embed runs the same
  check, and a vector size that changes later is refused.

### Local mode

`mode="local"` (or `EMBEDDING_MODE=local`) runs the model in your process. Options
that reproduce an existing setup exactly (unset means the library's own default):
`max_length` and `threads` and `cache_dir` (fastembed), `batch_size` (per call),
and for sparse models `local_engine="fastembed"` (default) or
`"sentence-transformers"` (then `model` is the full repository name). The two
sparse engines do not give identical vectors; pick the one your index was built with.
A region model's `embed_bed` also takes a gtars `RegionSet` here, embedded as it is.

## Errors

All derive from `EmbedError`.

| Class | When | What to do |
|---|---|---|
| `EmbedConfigError` | No URL or key, a rejected key (401/403), a wrong model route (404). Remembered for a minute. | Fix the configuration; do not retry. |
| `EmbedModelMismatch` (is an `EmbedConfigError`) | `check()` or the first embed found another model, vector size, dtype or truncation. | Fix the configuration or the index; do not retry. |
| `EmbedInputError` | The server refused this input (400, 413, 422), or the BED file is empty or unreadable. `.status` is the HTTP status (None when the client refused it before sending); `.reason` is the server's own explanation, or a short one of the client's. | Skip or fix that input; never requeue it forever. Show users `.reason`. |
| `EmbedUnavailable` | Server down, timed out, busy, rate limited past the budget, or a broken answer. `.retry_after` is set when the server said. | Retry later, or degrade. |
| `EmbedQuotaExceeded` (is an `EmbedUnavailable`) | The key's daily quota is used up. `.reset_seconds` says when it resets. | Stop until the reset; never worth sleeping inside a call. |

Error messages name the URL and the reason, never the key. `EmbedInputError.reason`
names neither the URL nor a local path: it is the only error text meant for users.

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

## Versions

- 1.4.0: a remembered 401/403/404 is forgotten after a minute, not kept until
  restart. Local `embed_bed` takes a gtars `RegionSet`, keeps the region vectors in
  one numpy array (about 400 bytes a region, not 3 KB) and returns numpy's float32
  mean, what geniml's BED2Vec returns. Local `embed_bed` reads gzipped bytes (it
  failed on them). Code written for 1.3.0 works unchanged.
- 1.3.0: `EmbedInputError.status` and `.reason`. `embed_sparse_query()`.
  `embed_bed(query=True)`. The first check of a server runs inside the calling
  request's budget, so a query takes about `query_timeout` even when the server
  has not answered since startup, and calls no longer queue behind another call's
  check. A region server must report region API version 1. Code written for 1.2.0
  works unchanged.
- 1.2.0: no entry (the list starts at 1.3.0).
