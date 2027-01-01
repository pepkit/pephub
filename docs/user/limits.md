# API limits

PEPhub's API is free and open to everyone. To keep it fast for everyone, it limits how many calls one caller can make.

| Who | Calls per minute | Calls per day | Searches per minute |
|---|---|---|---|
| Not signed in (per IP address; IPv6 addresses count per /64) | 60 | 1,000 | 10 |
| Signed in (per GitHub login) | 300 | 5,000 | 30 |

Searches are calls to `/api/v1/search/...`. They count as calls too.

Signing in raises your limits. You are signed in when you send a PEPhub token as `Authorization: Bearer <token>`. There are three ways to get one:

- the website: sign in with GitHub at [pephub.databio.org](https://pephub.databio.org);
- the command line: `peppy phc login` (from [peppy](/peppy/) 0.50 or newer);
- a script or CI job: create a PEPhub access token under *Developer settings* on the website.

Your website session and your scripts share one count per login.

## What you see

Over a limit, PEPhub answers `429 Too Many Requests` with a `Retry-After` header (in seconds) and this body:

```json
{"detail": {"error": "rate_limited", "message": "Too many requests from your address. Sign in to PEPhub for higher limits."}}
```

Wait for `Retry-After` seconds, then try again.

A token PEPhub did not issue, or an expired or revoked one, gets `401` with `"error": "invalid_token"`. Sign in again, or send no token at all.

## How much one call can ask for

A list returns at most 1,000 items per call and a search at most 100, and a search query can be at most 1,000 characters. Asking for more gets `422`; use `offset` (or `page`) to get the next ones. A request body can be at most 8 MB.

## What is not limited

- `/`, `/api/v1/`, `/api/v1/_version`, `/api/v1/service-info`, the health checks (`/health/live` and `/health/ready`), the API reference (`/api/v1/docs`) and `/openapi.json`.

Sign-in routes (`/auth/...`) have strict limits of their own, per IP address, on top of the limits above.

## Good habits

- Every call counts, including one that fails.
- To get all of GEO, download the archive (`GET /api/v1/namespaces/geo/archive` lists the files) instead of making one call per series.
- A sample table comes whole in one call: `GET /api/v1/projects/{namespace}/{project}/samples`.
- The numbers may change, so do not build them into your code. On a 429, wait for `Retry-After`.
