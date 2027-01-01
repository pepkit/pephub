# Changelog

This project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html) and [Keep a Changelog](https://keepachangelog.com/en/1.0.0/) format.

## [Unreleased]
- New health checks, with no sign-in and no limits: `GET /health/live` says the server is up, and `GET /health/ready` says it can reach its database (200 when up, 503 when not)
- New `GET /api/v1/service-info` says what the server is and its version, in the GA4GH service-info format

## [0.19.0] - 27-12-2026
- PEPhub now records what goes wrong and takes feedback, with [telltale](https://github.com/databio/telltale). **Send Feedback** is in the user menu for signed-in users; the note says who sent it, and PEPhub never asks for a contact
- The server records errors, empty searches, failed validations, rejected uploads and slow requests, by route and never by full URL, and keeps a project's name out of every record. It is off unless `TELLTALE_DB_URL` is set, and it never changes a response. See [server settings](developer/server-settings.md#usage-and-feedback-telltale)
- The website reports its own script errors, crashed pages and requests that got no answer, as route patterns rather than URLs
- Requires peprs 0.4.0. Sample names are now always text: `007` keeps its zeros, and a project whose sample names are all numbers can be validated and saved again. **API clients:** a sample named `1` now comes back as `"1"`. Projects saved earlier change the next time they are saved, and zeros they already lost do not come back
- More PEPs load instead of failing with a server error: configs with no `pep_version`, `append` and `imply` with numbers or true/false (samples get them as text), and `derive` naming a missing column
- A schema used for validation can import only schemas saved on PEPhub or on schema.databio.org
- Validation no longer looks for the files a schema lists under `tangible` or `files`, because PEPhub does not have a project's files
- Downloading a view as a zip works again
- Includes security fixes. Everyone running their own PEPhub should upgrade

## [0.18.1] - 23-12-2026
- Requires pepdbagent 0.13.2, which fixes older project versions losing rows or failing to open. Restoring an older version of a project is safe again
- A version saved before that fix, which cannot be rebuilt from what was stored, now says so plainly instead of failing with a server error. Opening one used to show a project with samples quietly missing, and restoring it deleted the rest. The project's current version is unaffected
- Forking a PEP now respects the Private switch and the description you type. A fork of a public project was created public even when Private was switched on, and the description was always copied from the original
- A fork of a private project stays private, and the reply and the fork window now say so, rather than leaving you thinking you made a public copy
- Forking without a name or a tag now keeps the original project's name and uses the `default` tag, and the reply reports the name and tag as they were stored. **API clients:** forking `ns/project:v2` with no `fork_tag` now gives `you/project:default`, where before it kept `v2`
- Saving a project now refuses, with a message, when it has changed since you opened it, instead of quietly undoing the newer work. The website sends the version it loaded; API clients can send `base_version` to get the same protection
- Uploading over an existing POP no longer turns it back into an ordinary PEP

## [0.18.0] - 22-12-2026
- `EMBEDDING_MODE=tei` is renamed to `EMBEDDING_MODE=remote`; the old name no longer works. New settings `EMBEDDING_TIMEOUT` and `EMBEDDING_QUERY_TIMEOUT` limit how long PEPhub waits for the embedding server
- Search embeddings go through one shared client, `pephub/_vendor/embedclient`, in both modes
- The API now has per-minute and per-day limits, five times higher when signed in, and a lower limit for search (`PEPHUB_LIMITS_MODE`, see API limits). A bad or expired token now gets 401 instead of being treated as no token
- The website no longer sends a placeholder token when signed out, and shows one message when a limit is reached
- "API keys" on the website are now called PEPhub access tokens
- List endpoints now return at most 1,000 items per call and search at most 100; a larger `limit` or `page_size` gets 422
- Command-line sign-in (`/auth/device`) now also returns a refresh token, exchanged at `POST /auth/token/refresh`; a chain of refresh tokens ends 60 days after sign-in. A refresh token stops working when PEPhub restarts; run `peppy phc login` again
- More security fixes. Everyone running their own PEPhub should upgrade:
    - Uploaded files can no longer have folders in their names, and a config can only name files that were uploaded with it
    - `$VARIABLES` in a PEP are no longer filled in from the server's settings
    - Private projects can no longer be starred or validated by people who can't see them
- Copying from a sample table no longer includes the hidden `ph_id` column ([#416](https://github.com/pepkit/pephub/issues/416))
- Fixed a security hole: HTML in a sample table cell ran in the browser of anyone viewing the table. Cells are now shown as plain text, and a cell holding 0 is no longer blank

## [0.17.0] - 24-11-2026
- Fixed a security hole: anyone could delete a public PEP without signing in. Deleting a PEP now needs write access to its namespace
- PEPhub can now get search embeddings from an embedding server (`EMBEDDING_MODE=tei`), which saves about 1.2 GB of memory. The default still loads the models in PEPhub. `HF_MODEL` is renamed to `EMBEDDING_DENSE_MODEL`
- Every server log line now names the logger it came from
- Fixed server errors for sign-in tokens that have no organizations list
- Fixed startup on newer FastAPI versions
- API requests no longer queue up behind slow database calls
- The namespace page loads faster and no longer shows cached data from the wrong request
- The archive tab shows loading and error states, and no longer shows an out-of-date archive size
- Switched linting from black to ruff, and replaced stale tests

## [0.14.0] - 18-09-2024
- Added BEDMS standardizer to PEPhub
- Updated schema endpoints 
- Added archive namespace endpoint
- Fixed multiple bugs
- A lot of UI work

## [0.13.0] - 25-07-2024
- Added schemas to the PEPhub
- Fixed a lot of ui issues #[360](https://github.com/pepkit/pephub/pull/360)

## [0.12.0] - 18-07-2024
- Fixed CTRL+K and CTRL+S not working  #350
- Added Project history #349
- Fixed PEPhub won't save a table without sample_name #347
- Fixed Moving to 'config' tab loses all unsaved changes in 'samples' tab #346
- Fixed Pasting csv file into pephub yields error #345
- Fixed UI is creating bogus column names when you remove existing columns. #344
- Fixed UI invents a column name #343
- Fixed UI issues with pasting a column header named 'sample_name' #342
- Fixed UI glitch reloads data on save #340
- Added Feature request: Ctrl+S to save #339
- Fixed pephub UI removes samples in progress if you switch to a different tab without saving #338
- Fixed pephub UI cannot delete a sample the intuitive way #337

## [0.11.9] - 02-07-2024

## [0.11.8] - 02-26-2024

- Fix some bugs introduced as a result of the last release:
  - tag's were being removed from the URL params when selecting a project view
  - stabilized query params along the way on the namespace page

## [0.11.7] - 02-22-2024

- Added interface for selecting and viewing project views
- optimized loading of very large sample tables

## [0.11.6] - 02-08-2024

### Fixed

- Docs and docs links
- Bug in handsontable
- Response errors in samples and views

### Added

- Namespace endpoint

## [0.11.5] - 02-02-2024

### Fixed

- POP updated
- Bug in updating project config file
- Subsample endpoint
- Lots more UI bugs that include some security vulnerabilities and stability issues

## [0.11.4] - 01-22-2024

### Fixed

- Downloading zip files

## [0.11.2] - 01-17-2024

### Added

- Add section to `/about` discussing browser support

## [0.11.1] - 01-17-2024

### Added

- `browserslist` support

### Changed

- `useBiggestNamespaces` no longer cached.

## [0.11.0] - 01-16-2024

### Added

- Group of PEPs, create a new type of PEP called a "POP" (a PEP of PEPs)
- Ability to star/favorite a PEP
- Updated search functionality to be more robust

### Changed

- Switch to `fastembed` for query embeddings to lower container size
- Minor UI updates

## [0.10.5] - 12-04-2023

### Changed

- optimized web interface fetching of PEP annotation data.

### Added

- project annotation endpoint (#234)

# [0.10.4] - 10-02-2023

### Fixed

- PEP zip downloading

# [0.10.3] - 08-31-2023

### Changed

- Add support for twitter cards, change some things.

# [0.10.2] - 08-31-2023

### Changed

- Changed image link for open graph image

# [0.10.1] - 08-30-2023

### Changed

- Add opengraph image link

# [0.10.0] - 08-24-2023

### Added

- Date filter to project annotation endpoint

## [0.9.9] - 08-22-2023

### Changed

- schema tag URL to route to schema splash page

## [0.9.8] - 07-24-2023

### Fixed

- cant add a PEP to a namespace if you don't have any to begin with

## [0.9.7] - 07-24-2023

### Fixed

- sample table would exhibit odd, erratic behavior if column names were left blank
- alnding page styling was not optimal

## [0.9.6] - 07-20-2023

### Fixed

- Upload raw project errors

### Changed

- More stylish landing page that exemplifies pephub features
- Better error handling on queries

## [0.9.5] - 07-19-2023

### Fixed

- Changing sample_name error

### Added

- Landing sample table
- UI tweaks
- About page (In progress)
- Sample, subsample, config update simultaneously when saved

### Changed

- Landing page

## [0.9.4] - 07-18-2023

### Fixed

- Typo in tooltip for search bar

### Added

- Tooltip on landing page namespace list

### Changed

- Styling of landing namespaces to more clearly indicate they are links

## [0.9.3] - 07-17-2023

### Changed

- Styling updates
- Landing tooltips
- Minor UI updates

## [0.9.2] - 07-12-2023

### Fixed

- validating was not firing when updating sample table, subsample table, or config

### Added

- github organizations UI visibility
- schema tag has link to schema

## [0.9.1] - 07-11-2023

### Fixed

- forking was broken
- order in config file was incorrect

### Added

- config endpoint

## [0.9.0] - 07-05-2023

### Fixed

- description updating was broken
- strip markdown in description of projects in project list
- sample table stability updates

### Added

- better authentication awareness, app now checks for login status on every render, removes session if no longer valid
- added basic subsample table editing
- better validation error messages for universal validator

## [0.8.4] - 06-21-2023

### Fixed

- lots of sample table editing bugs
- sample table editing now works as expected
- logging in sent you to the homepage no matter what

### Changed

- authentication uses `localStorage` instead of browser cookies
- forking a PEP brings in the description of the PEP
- landing page changes

## [0.8.3] - 06-11-2023

### Fixed

- schema validation error causing crash in production.

## [0.8.2] - 06-11-2023

### Fixed

- Dockerfile build error due to missing `gcc` dependency.

## [0.8.1] - 06-11-2023

### Fixed

- Dockerfile build error due to `psycopg2` issue.

## [0.8.0] - 06-09-2023

### Fixed

- Sample table editing had bugs
- Width of sample table was incorrect
- Not found projects would load forever
- Case-sensitivity was causing errors
- Search links were not working

### Added

- Interface updated to support new features
- Markdwon support for PEPs
- Assign schemas to PEPs
- Ability to sort PEPs on namespace page
- Database setup is now streamlined

### Removed

- `cli` is now deprecated

## [0.7.4] - 2022-04-15

### Fixed

- Couldnt remove columns from sample table
- Drag n Drop was broken -> now fixed
- Fix sample table editing due to trailing commas
- File upload now fixed

### Changed

- Redesign project page for a better user experience
- Key binding for global search is now better

### Added

- CSS utility classes for better styling

## [0.7.4] - 2022-04-15

### Fixed

- Dockerfile not pulling in `/public` from `web/`

## [0.7.3] - 2022-04-15

### Changed

- Fixed dependencies to _actually_ install the `cpu` only version of `torch`
- Added new macOS dependencies to support native development/deployment

## [0.7.2] - 2022-04-14

### Changed

- Fix bug that was deleting images from the frontend

## [0.7.1] - 2022-04-14

### Changed

- Optimized Dockerfile for faster, slimmer deployments

## [0.7.0] - 2022-04-14

### Fixed

- Private projects were viewable to those not logged in
- Some projects were causing 500 server errors

### Added

- Device authentication flow
- Ability to "fork" a PEP
- Web interface lets you download a zip file of a PEP
- New submission flow for JSON representation of a PEP

### Changed

- Reimplemented web interface in React.js
- New deployment strategy that uses `uvicorn` instead of `pip install .`

## [0.6.0] - 2022-03-06

### Fixed

- Buffering configuration file
- Saving failures in production
- Renewed login bug

### Added

- Advanced searching features like score, offset, limit
- Ability to add a "blank" PEP
- Web-based metadata builder UI basics

### Changed

- Use `Authorization Bearer` headers to authenticate requests with the API
- Include nunjucks through CDN
- Switch `env` files to take advantage of `pass`

## [0.5.0] - 2022-01-17

### Added

- New landing page
- New namespace page
- Ability to edit PEPs with the new project edit page
- Vector search for PEPs

### Changed

- Moved api endpoints to `/api/v1`

### Removed

- Removed `/view` endpoints

## [0.4.0] - 2022-11-09

### Added

- Sort PEP's by authentication state (private PEPs)
- New and improbed web validator (thanks Alip!)

### Changed

- Revamped `pepdbagent` with better stability and type safety

## [0.3.0] - 2022-09-07

### Added

- User authentication to submit PEPs
- More thorough out `/view` endpoints
- More PEPs 🎉
- Users can now specify a `?tag=` query parameter to fetch a PEP by its tag.

### Changed

- PEPhub is now backed by a postgres database
- Utilizes `pepgbagent` to interface with database

## [0.2.0] - 2022-06-16

### Added

- Better `/view` endpoints (switch from cards to tables)
- More namespace endpoints
- Sample view endpoints

### Fixed

- Poor output of `/pep-list`
- filters wrapped in `json`
- `pephub` version missing

## [0.1.0] - 2022-05-16

### Added

- Endpoints for converting stored PEPs using filters.
- dotfiles (`.pep.yaml`) are now standardized
- removed redundant `_project` representation from endpoints

### Fixed:

- project endpoints are no longer case-sensitive
- don't open demo links in new window
- better splash page styling
- no more pinned requirements file

## [0.0.1] - 2021-11-03

### Added

- Initial release
