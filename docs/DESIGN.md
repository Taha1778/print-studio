# Print Studio design document

Status: implementation reference, November 2026. This document describes the deployed code, including its current limitations. Historical UI review files are background notes, not architecture contracts.

## Purpose and scope

The owner records print-studio sales, receipts, bills, payments, filament movements, equipment and owner financing. The dashboard makes the existing accrual-accounting workbook usable on an iPhone, iPad and laptop without requiring Excel for every entry. SQLite keeps interactive operations on the server fast. The original workbook remains available in Drive and synchronizes in both directions.

Separate workflows help avoid confusing revenue with cash, supplier obligations with payments, or filament purchases with material consumed. AI assists with classification and missing information; it does not own credentials, arbitrary SQL, file access or message delivery.

## Components and deployment

```mermaid
flowchart LR
    Browser[Browser / installed PWA] --> HTTPS[HTTPS ingress]
    HTTPS --> Dashboard[Dashboard container :8765]
    Dashboard --> SQLite[(SQLite accounting + inbox)]
    Dashboard --> Sync[60-second sync thread]
    Sync <--> Drive[Approved Drive Excel workbook]
    Dashboard --> Runner[Restricted AGY CLI subprocess]
    Runner --> AI[Antigravity provider]
    Meta[Meta webhooks] --> HTTPS
    Dashboard -. gated test sends .-> Meta
    MapBrowser[Codebase-map browser] --> FlowPlan[FlowPlan container :8766]
    FlowPlan --> MapState[(Separate JSON state)]
```

| Component | Files | Responsibility and importance |
|---|---|---|
| PWA shell | `studio/public/index.html`, `manifest.webmanifest`, `pwa.js`, `sw.js`, icons | Routes and install metadata; caches the application shell. API data always stays live. |
| Dashboard UI | `app.js`, `style.css`, `sync.js` | Table browsing, charts, forms, chat, connection state and sync conflict review. Mobile keyboard layout uses the visual viewport. |
| HTTP/application layer | `studio/server.py` | Authentication, route dispatch, data validation, workbook schema, financial views and accounting writes. |
| Accounting store | `studio/sqlite_workbook.py` | SQL cell values, version checks, audit records, snapshots, in-memory workbook reconstruction. |
| Drive adapter | `studio/drive_workbook.py` | Service-account authentication, MIME/version checks, memory-only download and conditional upload. |
| Sync worker | `studio/workbook_sync.py` | Three-way row merge, conflict recording and retryable synchronization. |
| AI runner | `studio/agent_runner.py` and role prompts | Serializes CLI calls, removes application credentials from child environment, disables tools, parses JSON and classifies errors. |
| Messaging | `studio/messaging.py`, `public/messages.*` | Signed webhooks, inbox, durable jobs, draft/review states, allowlisted test sending. Separate from accounting entries. |
| Codebase map | `flowplan/server.py`, `flowplan/public/`, `studio/flowplan_store.py` | Independent visual dependency graph and editable card metadata. It has no accounting or AGY credential mounts. |
| Containers | `Dockerfile`, `flowplan/Dockerfile`, `compose.yaml` | Reproducible service boundaries, persistent mounts, loopback bindings, health checks and restart policies. |
| Test runner | `Dockerfile.test`, `tests/` | Unit/HTTP tests with isolated fixtures and no external networking in the Compose test service. Browser scripts provide separate frontend checks. |
| Optional ingress | Compose `cloudflared` service | Publishes a configured hostname over HTTPS through an outbound tunnel; only receives its own tunnel token. |

AGY is a CLI executed by the dashboard, not a standalone HTTP service. It is installed in that image and has its own persistent sign-in directory. SQLite is an embedded library, not a service to run in another container. Drive, Meta and the AGY provider are external services and are not copied by Docker.

## Why this stack

| Choice | Reason in this project | Alternative and tradeoff |
|---|---|---|
| Plain JavaScript/CSS/HTML | The UI is a bounded dashboard with tables, charts and forms. It needs no browser framework runtime or frontend build pipeline. | React/Next.js could help with larger component teams and complex routing, but add dependencies, build tooling and potentially another server. |
| Python 3.12 | Fits workbook processing, validation and integration code in one runtime. | Node works well for web services; adopting it here would still require an Excel manipulation strategy and rewriting current Python logic. |
| Standard-library HTTP server | Small dependency footprint and direct application control for a small single-owner installation. | FastAPI/Django provide more mature middleware, authentication patterns and request handling. The current server is not designed as a high-traffic multi-tenant platform. |
| SQLite, not MongoDB | Local transactional changes, unique cell keys, version checks and audit records fit a single-server workload. No network DB credentials, daemon or separate backup service are needed. | MongoDB suits document-centric workloads and distributed deployment, but would add an operational service without solving this workbook's formula/row compatibility. PostgreSQL is the more natural later choice for many writers and normalized financial entities. |
| Workbook-compatible SQL cells | Preserves the owner's existing layouts, formulas, validation and sheet names during migration. | A normalized invoice/payment schema would improve constraints and reporting but requires a deliberate migration and a new Excel mapping. This implementation is not that normalized schema. |
| openpyxl | Reads/writes Excel structure and lets the application preserve the workbook in memory. | A spreadsheet calculation service could recalculate every formula, but adds runtime cost and a separate dependency. openpyxl does not recalculate formulas. |
| Drive Excel sync | Lets the owner continue working in Excel while the dashboard uses faster local persistence. | A database-only app is simpler and avoids merge conflicts, but loses the requested two-way workbook workflow. |
| AGY CLI | Reuses the owner's chosen provider and existing sign-in; model/effort are set to low-latency defaults. | A direct model API can give better streaming/control, but requires separate API credentials, integration and billing decisions. |
| PWA instead of native app | One web codebase serves phones, tablets and computers, including Home Screen installation. | SwiftUI/React Native could provide actual OS navigation and keyboard behavior, but require native packaging and additional platform work. The bottom bar here is web UI styled like iOS, not a UIKit control. |
| Docker Compose | Defines all local service processes, configuration and storage in one file, without assuming Python is installed on the target host. | Kubernetes adds orchestration overhead not justified by this single-server application. |
| Optional Cloudflare tunnel | Gives HTTPS without inbound firewall ports or a certificate process in the dashboard. | Tailscale Serve suits private device access; Funnel or a reverse proxy can publish the app. Those are alternative ingress choices rather than required dashboard dependencies. |

## Accounting read and write flows

1. At startup the configured SQLite database must exist and pass a quick integrity check. The import command initializes it from the approved Drive workbook only; it refuses replacement of an existing database.
2. `GET /api/state` reconstructs the workbook from SQL values and its template, exposes permitted sheet schemas and rows, and reads report caches. Filament stock is also calculated directly from stock movements.
3. Manual entry uses a sheet's allowed input fields. Formula columns and calculated reports cannot be targeted. Dates, finite numbers, identifiers and filament registration rules are validated before writing.
4. A write acquires the application lock, checks the expected version in a SQLite transaction, records changed cells in the audit table and increments the version. It creates a private snapshot before the write.
5. The browser refreshes saved state. The sync thread subsequently reconciles it with Drive.

SQLite stores workbook bytes in `workbook.template` and `sync_state.baseline`. There is no separate server `.xlsx` copy, but these BLOBs are still persistent workbook data and must be protected and backed up.

## Synchronization and conflicts

The worker runs immediately on startup and waits 60 seconds between completed runs. It compares baseline, database and Drive rows. Identical rows pass through; a change on one side replaces the unchanged side. A differing change on both sides is a conflict. Even edits to different cells in the same row can conflict: the merge unit is the row, not the individual cell.

Conflict choices are keyed by a digest of the versions being reviewed. Changed or stale choices are refused. All unresolved conflicts must be reviewed before the combined write proceeds. The database commits before the Drive upload; an upload failure preserves the previous baseline for retry. Drive version checks and an available ETag reduce stale overwrites; this is not a distributed transaction across Google and SQLite.

Sheet-name changes and incompatible layout changes stop synchronization. Avoid reordering rows, inserting arbitrary sheet layouts or changing workbook contracts without a migration: positional rows are not globally stable business IDs. When Drive is temporarily unavailable, SQLite reads/writes can continue and the sync status reports the error. This differs from the older Drive-only implementation.

## Assistant flow and limits

The server supplies the role prompt, exact editable field names, allowed dropdown values and relevant IDs. A clarification returns without writing. A complete first-turn proposal is summarized and given a server confirmation token. Confirming that unchanged proposal can save without another model call. Tokens expire after 15 minutes, are kept only in memory, and cache successful responses to reduce duplicate writes from retries. After clarification turns, a complete validated draft can save directly.

CLI arguments use `accept-edits`, `gemini-4-hydrogen-low` and `--effort low`, with a 60-second CLI print timeout and 70-second process timeout. Requests are serialized. Tool permissions deny file, command, network and MCP tools. The child environment is an allowlist and does not contain Drive, Meta, dashboard or tunnel secrets. The temporary working directory contains only the generated agent definition. The CLI still needs its own account sign-in, and these controls do not make it a separate OS security boundary from the dashboard.

## Messaging boundary

Webhooks use HMAC-SHA256 verification with `INSTAGRAM_APP_SECRET` and deduplicate event IDs. Conversations, jobs, drafts and delivery state live in a separate SQLite file. A server policy decides whether a reply is queued, reviewed or blocked. Incoming text and model output do not authorize arbitrary delivery or accounting writes.

The simulator stays inside the dashboard. Live delivery requires an enabled flag, configured API credentials, an allowlisted recipient, a valid messaging window and an eligible reply. Exact owner-approved FAQ replies and an explicit test-only AI mode are handled separately. Ambiguous transport results are marked uncertain rather than blindly retried. The messaging integration currently refuses accounting writes.

The sender URL is `graph.instagram.com/{version}/{account}/messages`. Successful delivery with the currently supplied credentials has not been established; Facebook Login token support is not implemented. Do not equate receiving a webhook or drafting text with successfully sending a DM.

## Security, persistence and deployment boundaries

- API keys/passwords belong in ignored `.env` files. The Drive credential is base64-encoded JSON parsed in memory; base64 is not encryption. Values are injected at runtime, not copied into image layers or docs.
- AGY's provider-managed sign-in cache persists under the private `agy-home` mount. This cache is distinct from configurable API keys and never enters Git or the Docker build context.
- The dashboard uses optional HTTP Basic authentication. Compose defaults to requiring a password. Host/origin checks apply to normal mutation requests; signed webhooks have their own verification path. This is single-owner authentication, not per-user authorization.
- Local ports bind to `127.0.0.1`. The optional tunnel exposes the dashboard only. FlowPlan has no application login and must stay private or sit behind an independently protected ingress.
- Run only one dashboard replica against these files. Locks and pending AI confirmations are process-local. Multiple replicas require a redesigned queue, distributed coordination and storage strategy.
- The example configuration contains no real credentials. The ignore rules and staged-file scan protect publication; Docker administrators can still inspect container environments and must be trusted.
- Backups contain financial/customer records. Database snapshots are local recovery points, not disaster recovery. Keep an encrypted off-host backup and test restoration.

## UI design

The interface uses a restrained dark green palette, translucent panels, visible connection state, typography-based hierarchy and compact icon navigation. Transitions should move a small amount and respect reduced-motion preferences. Tables keep wide content in their own scroll region; filtering, sort direction and paging reduce scanning effort. A detail dialog makes full rows readable on small screens.

On mobile, the navigation dock reserves safe-area space. Chat and composer share a bounded flex layout, and keyboard detection uses `visualViewport` to keep typed text visible. The app shell and icon are versioned for PWA updates. Input text avoids iOS focus zoom; user-scale restrictions are present at the owner's request and are an accessibility tradeoff to reconsider.

## Known limits and evolution

There is no bank-feed connector, arbitrary RAG/document ingestion pipeline, multi-user role system, native iOS navigation bar or offline mutation queue. Charts that rely on Excel's cached results can be blank/stale after writes until a calculation-capable spreadsheet client refreshes them. AGY is a network-dependent subprocess and can time out despite fast model settings. Current HTTP hosting and storage suit a small single-owner installation, not a public multi-tenant finance service.

Future work should prioritize durable request idempotency, independent formula calculation, stable row/entity IDs, stronger account/session controls and a verified provider-specific Instagram authentication path before adding more integrations.
