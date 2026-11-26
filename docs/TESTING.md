# Testing and release checks

## Unit, HTTP and integration tests in Docker

```sh
docker compose --profile test run --build --rm tests
```

The test image contains source and fixtures only. It receives no `.env`, account credentials, production data mount or AGY profile. Compose disables its external network. The server-import fixture prevents `.env` loading and stops the live messaging worker from starting.

Tests cover editable-ledger validation, formula preservation, clarifications, confirmation replay, invalid/stale confirmation tokens, SQLite audit/versioning/backup, row-level three-way sync conflicts, Drive version checks, HTTP authentication/origin gates, messaging signatures, deduplication and delivery gates, FlowPlan persistence and environment-only credentials. Provider calls are mocked: passing tests is not proof of live Google/Meta/AGY access.

## Browser regression scripts

For development, create an isolated Python environment and install Playwright (these are development dependencies, not dashboard runtime dependencies):

```sh
python3 -m venv .venv
.venv/bin/pip install -r studio/requirements.txt playwright
.venv/bin/playwright install --with-deps chromium
.venv/bin/python tests/browser_workflows.py
.venv/bin/python tests/browser_edges.py
.venv/bin/python tests/browser_database_sync.py
.venv/bin/python tests/browser_tabs.py
.venv/bin/python tests/browser_mobile_chat.py
```

Each script starts a local static server and intercepts API requests with fixtures. They must not send entries to production. Coverage includes table navigation/search/sort/pagination, forms and error states, chat, sync conflict review, tab alignment and mobile/iPad/desktop geometry. Keyboard checks simulate visual-viewport changes and safe-area space; they do not replace a physical iOS keyboard/device test.

## Container smoke tests

Build the application images and start a second dashboard with a generated fixture database, a temporary data mount, disabled sync/AGY and a separate ephemeral loopback port. Verify health, a 401 without login, authenticated `/api/state` and static assets. Remove only those temporary containers and fixture directories afterward. Do not import fixtures into the live database.

A fresh real installation additionally needs the guarded Drive import described in the deployment guide. The import is not automatically run by tests.

## Continuous integration

The GitHub workflow runs the Docker backend suite and Chromium browser scripts on pushes and pull requests. It has read-only repository permissions and receives no business credentials.

## Before publishing code

Stage only intended source/config/docs/tests, then run:

```sh
python3 scripts/check-secrets.py
git diff --cached --check
```

The scanner checks the staged snapshot, rejects runtime/credential file paths, detects common private-key/token signatures, and compares against secret values in local root `.env` files without printing them. It is a practical additional check, not proof that every conceivable credential format is detectable. It does not scan previous Git history; keep real secrets out of commits from the start.

Review `git diff --cached --stat` and ensure databases, `.env` files, AGY caches, Excel exports and downloaded keys are absent. `.env.example` must contain only blank secrets and safe examples.
