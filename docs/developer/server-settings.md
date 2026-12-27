# Server Settings

Server settings are supplied through environment variables. You may choose to manually export/inject these variables, or you can provide the server with a `.env` file. Upon server start-up, these variables will be injected into the environment.

## Quick Find

- [Server Settings](#server-settings)
  - [Quick Find](#quick-find)
  - [General](#general)
  - [Postgres](#postgres)
    - [`POSTGRES_HOST`](#postgres_host)
    - [`POSTGRES_DB`](#postgres_db)
    - [`POSTGRES_USER`](#postgres_user)
    - [`POSTGRES_PASSWORD`](#postgres_password)
    - [`POSTGRES_PORT`](#postgres_port)
  - [Qdrant](#qdrant)
    - [`QDRANT_HOST`](#qdrant_host)
    - [`QDRANT_PORT`](#qdrant_port)
    - [`QDRANT_ENABLED`](#qdrant_enabled)
    - [`QDRANT_API_KEY`](#qdrant_api_key)
  - [Github Client](#github-client)
    - [`GH_CLIENT_ID`](#gh_client_id)
    - [`GH_CLIENT_SECRET`](#gh_client_secret)
    - [`REDIRECT_URI`](#redirect_uri)
  - [Search embeddings](#search-embeddings)
    - [`EMBEDDING_MODE`](#embedding_mode)
    - [`EMBEDDING_DENSE_MODEL`](#embedding_dense_model)
    - [`EMBEDDING_SPARSE_MODEL`](#embedding_sparse_model)
    - [`EMBEDDING_DENSE_URL`](#embedding_dense_url)
    - [`EMBEDDING_SPARSE_URL`](#embedding_sparse_url)
    - [`EMBEDDING_API_KEY`](#embedding_api_key)
    - [`EMBEDDING_TIMEOUT`](#embedding_timeout)
    - [`EMBEDDING_QUERY_TIMEOUT`](#embedding_query_timeout)
  - [API limits](#api-limits)
  - [Usage and feedback (telltale)](#usage-and-feedback-telltale)

## General

Coming soon...

## Postgres

### `POSTGRES_HOST`

- Description: Hostname of the PostgreSQL server
- Required: Yes
- Default Value: localhost

### `POSTGRES_DB`

- Description: Name of the PostgreSQL database
- Required: Yes
- Default Value: pephub

### `POSTGRES_USER`

- Description: PostgreSQL username
- Required: Yes
- Default Value: postgres

### `POSTGRES_PASSWORD`

- Description: PostgreSQL password
- Required: Yes
- Default Value: docker

### `POSTGRES_PORT`

- Description: PostgreSQL port
- Required: Yes
- Default Value: 5432

## Qdrant

### `QDRANT_HOST`

- Description: Hostname of the Qdrant server
- Required: No
- Default Value: localhost

### `QDRANT_PORT`

- Description: Port of the Qdrant server
- Required: No
- Default Value: 6333

### `QDRANT_ENABLED`

- Description: Enable/disable Qdrant functionality
- Required: No
- Default Value: False

### `QDRANT_API_KEY`

- Description: API key for connecting to Qdrant
- Required: No
- Default Value: Not applicable

## Github Client

### `GH_CLIENT_ID`

- Description: GitHub client ID
- Required: Yes
- Default Value: Not applicable

### `GH_CLIENT_SECRET`

- Description: GitHub client secret
- Required: Yes
- Default Value: Not applicable

### `REDIRECT_URI`

- Description: URI to redirect to after GitHub OAuth flow
- Required: Yes
- Default Value: http://localhost:8000/auth/callback

## Search embeddings

Semantic search turns each query into a dense vector and a sparse vector. They must come from the same models that built the Qdrant index. PEPhub can load the models itself (`local` mode), or ask a server that speaks the Hugging Face [Text Embeddings Inference](https://github.com/huggingface/text-embeddings-inference) (TEI) API (`remote` mode). Remote mode saves about 1.2 GB of memory.

Local mode needs the ML libraries, which are in their own requirements file. The Docker images include them, unless you build with `--build-arg LOCAL_EMBED=false`:

```bash
uv pip install --torch-backend cpu -r requirements/requirements-embed-local.txt
```

When Qdrant is enabled, PEPhub checks the setup at startup. It stops if a server serves the wrong model, rejects the key, or gives vectors that do not fit the Qdrant collection. If the server is down, PEPhub still starts, and searches return a 503 error until the server is back.

### `EMBEDDING_MODE`

- Description: `local` loads the models in PEPhub; `remote` gets the vectors from embedding servers that speak the TEI API
- Required: No
- Default Value: `local`

### `EMBEDDING_DENSE_MODEL`

- Description: Dense model. Local mode loads it; remote mode checks that the server serves it
- Required: No
- Default Value: `sentence-transformers/all-MiniLM-L6-v2`

### `EMBEDDING_SPARSE_MODEL`

- Description: Sparse model, used the same way
- Required: No
- Default Value: `prithivida/Splade_PP_en_v2`

### `EMBEDDING_DENSE_URL`

- Description: Remote mode: base URL of the dense model server, for example `https://embeddings.example.org/tei/all-MiniLM-L6-v2`
- Required: In remote mode

### `EMBEDDING_SPARSE_URL`

- Description: Remote mode: base URL of the sparse model server, for example `https://embeddings.example.org/tei/splade-pp-en-v2`. Needed when the Qdrant collection has sparse vectors
- Required: In remote mode, for hybrid search

### `EMBEDDING_API_KEY`

- Description: Remote mode: key sent as `Authorization: Bearer <key>`
- Required: No

### `EMBEDDING_TIMEOUT`

- Description: Remote mode: seconds one request may take, retries included
- Required: No
- Default Value: `10`

### `EMBEDDING_QUERY_TIMEOUT`

- Description: Remote mode: seconds one search query may take to embed (never more than `EMBEDDING_TIMEOUT`)
- Required: No
- Default Value: `5`

## API limits

PEPhub limits API calls per minute and per day: per IP address for callers who are not signed in, and per GitHub login for signed-in callers (see [API limits](../user/limits.md)). The counts live in the server's memory, so PEPhub must run exactly one worker; with more, each would allow the full limit. Counts start over when the server restarts. A call is counted when it arrives, so a call that fails still counts.

| Env var | Default | Meaning |
|---|---|---|
| `PEPHUB_LIMITS_MODE` | `enforce` | `off`: no limits. `report`: log each call that would be refused, and refuse nothing. `enforce`: refuse with 429. Sign-in routes have their own limits, which apply in `report` too. An expired token, or one PEPhub did not issue, gets 401 only in `enforce`; in `report` it is logged and treated as no token |
| `PEPHUB_CLIENT_IP_HEADER` | unset | Header that holds the caller's address, set by the proxy in front of PEPhub (`X-Real-IP`). Unset: the socket peer, which behind a proxy puts every caller in one count |
| `PEPHUB_ANON_PER_MINUTE` | `60` | Calls per minute per IP address (IPv6 per /64), not signed in |
| `PEPHUB_ANON_PER_DAY` | `1000` | Calls per day per IP address, not signed in |
| `PEPHUB_USER_PER_MINUTE` | `300` | Calls per minute per signed-in login |
| `PEPHUB_USER_PER_DAY` | `5000` | Calls per day per signed-in login |
| `PEPHUB_ANON_SEARCH_PER_MINUTE` | `10` | Calls to `/api/v1/search/` per minute per IP address, not signed in |
| `PEPHUB_USER_SEARCH_PER_MINUTE` | `30` | Calls to `/api/v1/search/` per minute per signed-in login |

In `report` mode each call that would be refused logs one line, `limits report: would refuse kind=<anonymous|user> bucket=<tag> limit=<minute|day|search> <method> <path>`, or `kind=invalid_token` for a bad token. The tag is a short hash, the same for one caller all day, so the log can count distinct callers without holding addresses or logins.

## Usage and feedback (telltale)

Telltale records what goes wrong (errors, dead ends, slow requests), who called (the website, PEPhubClient, agents, crawlers), and the notes people send with **Send feedback** in the user menu. It never changes a response, and it is off unless `TELLTALE_DB_URL` is set.

The package is copied into `pephub/_vendor/telltale` and `web/src/vendor/telltale` by telltale's `scripts/vendor.sh`; never edit those copies. PEPhub's own side is `pephub/telltale_app.py`, which is imported above `clear_environment()` in `pephub/main.py`, because every `TELLTALE_*` setting is read while that module is imported. A setting read after that call comes back empty.

Telltale needs no secret of its own. The secret that hashes user ids is derived from `GH_CLIENT_SECRET`, so the same login hashes the same way across restarts.

Only a signed-in user may send a note or a browser error report. Anyone else gets what PEPhub answers for a path it does not have, and nothing is stored.

| Env var | Default | Meaning |
|---|---|---|
| `TELLTALE_DB_URL` | unset | Where telltale keeps its own tables. `app` means PEPhub's own database (the `POSTGRES_*` settings), in a schema named `telltale`. Unset: telltale is off |
| `TELLTALE_ADMIN_KEY` | unset | A key that reads and edits the data, 16 characters or more. The lab portal does not need one, because it signs its calls. Keep it in SSM, never in this file |
| `TELLTALE_PORTAL_ISSUER` | unset | `https://lab.databio.org`, so the lab portal's signed calls are accepted without a stored key. This is PEPhub's name for telltale's own `TELLTALE_TRUSTED_ISSUER`; either sets it |
| `TELLTALE_ADMINS` | unset | GitHub logins (comma separated) who may read the telltale API at `/api/v1/_telltale` with their own PEPhub sign-in. Empty means nobody |
| `TELLTALE_PRIVATE_DATA` | `false` | `true`, because PEPhub holds private projects: the messages of 4xx errors and dead ends are then not stored |
| `TELLTALE_ANON_CONTACT` | `false` in PEPhub | PEPhub never asks for a contact, so one sent anyway by a caller who is not signed in is dropped. Set it to `true` to keep one |
| `TELLTALE_ENV` | `local` | `production`, `dev` or `local`: the label stored with each record |
| `TELLTALE_REPO`, `TELLTALE_REPO_PRIVATE` | unset, `false` | `pepkit/pephub` and `false`, so the console can open an issue |
| `TELLTALE_PROXY_HOPS` | `0` | Trusted proxies in front of PEPhub, so telltale sees each caller's address. It reads `X-Forwarded-For`, not the `X-Real-IP` that PEPhub's own limits use; set it only if the proxy sets and sanitises `X-Forwarded-For` |
| `TELLTALE_SECRET` | from `GH_CLIENT_SECRET` | Overrides the hashing secret |

Every other `TELLTALE_*` setting is in [telltale's configuration reference](https://github.com/databio/telltale/blob/main/docs/reference/configuration.md).

Telltale creates its own tables the first time the server starts with `TELLTALE_DB_URL` set, so there is no migration to run. With `TELLTALE_DB_URL=app` the Postgres user needs permission to create a schema in PEPhub's database. Records older than 90 days are pruned once a day (`TELLTALE_RETENTION_DAYS`); feedback notes are never deleted.

Telltale's own routes (`/api/v1/_telltale/...`) are outside PEPhub's API limits, because they check who is calling themselves, with their own keys and their own per-address lockout. `POST /api/v1/feedback` is not: it takes a PEPhub token and counts like any other call.

Production and dev set these in `deployment/task_defs/*.json`, except `TELLTALE_ADMIN_KEY`, which neither uses.
