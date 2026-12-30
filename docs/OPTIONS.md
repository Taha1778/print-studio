# Print Studio options and controls

This is the current UI/configuration reference. The [workbook guide](../WORKBOOK_GUIDE.md) explains the individual accounting columns and sample transactions. Names and dropdown choices in entry forms are derived from the actual workbook; the application does not define a second independent chart of accounts.

## Navigation

| Page | What it shows | Typical use |
|---|---|---|
| Overview | Financial metrics, performance and supporting charts | See revenue, profit, cash, receivables, payables and inventory together. Missing results show as unavailable, not invented zeroes. |
| Antigravity | Transaction conversation and entry results | Describe one real event, answer missing-detail questions and inspect the saved fields. |
| Charts | Revenue/profit trend and comparison charts | Compare months, margin and balances using saved workbook figures. |
| Filament inventory | Filament stock and movement ledger | Check remaining grams; record purchases/use/adjustments with an exact SKU. |
| Supplier dues | AP Aging, Costs & Bills, Supplier Payments | Separate what is owed from what has been paid. AP means accounts payable. |
| Money in | Income Statement, Sales, Receipts, AR Aging | Separate earned revenue, cash received and unpaid invoices. AR means accounts receivable. |
| Orders & IDs | Job Costing, Sales, Receipts | Find the exact job/invoice/customer references before linking an entry. |
| Workbook tables | All exposed ledgers and reports | Browse tables that do not have a dedicated navigation shortcut. |
| Owner equity | Contributions, draws, earnings and closing equity | Review owner financing or add a Capital & Loans movement. |
| More (mobile) | Filament, suppliers, money in, orders and equity | Opens the secondary page menu; selecting an item closes it. |

The desktop rail and mobile dock are web controls. Browser Back/Forward works with hash routes. Installed-PWA appearance depends on the browser/OS; it is not a native application binary.

## Header, tables and reports

| Control | Behavior |
|---|---|
| Records connected / connection indicator | Shows fetch status. Clicking retries the records request. It does not sign AGY in or prove Instagram delivery works. |
| Export Excel | Downloads an in-memory workbook reconstructed from the database. It does not force a Drive sync or refresh Excel formula caches. |
| Sheet tabs | Select a table within the current page. Only that table's rows and controls are shown. |
| Search this table / clear | Filters the current table's visible records. Clear restores the full view. It does not search all accounting tables at once. |
| Column heading | Sorts by that column and changes direction on another click. The active sort arrow shows ascending/descending order. Sorting changes the view, not workbook row order. |
| Rows: 25, 50, 100 | Selects the page size. |
| Previous / next arrows | Move through filtered record pages. Disabled at the ends. |
| Table scroll region | Keeps wide tables horizontally scrollable and long results within the content area. Touch/pointer scrolling does not change saved rows. |
| Record details | Selecting a record opens its full labeled values in a dialog. Close dismisses it. |
| New entry | Opens allowed input fields for the selected editable ledger. It is unavailable for calculated reports. |
| Save entry / cancel | Save validates and appends a row; Cancel closes without writing. Validation errors stay in the form. There is no general row-edit/delete UI. |
| Add movement | Opens an owner-financing entry in Capital & Loans. |
| All months / month selector | Highlights a selected month in the performance chart. It does not change the workbook's reporting-period settings or filter all tables. |
| Income Statement basis | Explanatory calculation context remains in workbook data; the main financial table focuses on line item and amount. |

## Entry types

| Ledger | What belongs here | Example distinction |
|---|---|---|
| Sales | Earned invoices | Earned sale of EGP 500, even if the customer has not paid yet. |
| Receipts | Customer receipts, advances or their applications | Receiving EGP 500 is a separate event from issuing the invoice. |
| Costs & Bills | Supplier bills/obligations with treatment | An inventory purchase is not automatically an operating expense. |
| Supplier Payments | Actual supplier settlements | Payment reduces a bill balance; creating the bill does not create a payment. |
| Filament Inventory | Dated stock movements in grams | Purchase adds grams; Used records consumption. |
| Fixed Assets | Durable equipment and disposal data | Printer acquisition, useful life and disposal information. |
| Capital & Loans | Owner contributions/draws and loan movements | Owner funding is not sales revenue. |
| Accruals | Earned/incurred amounts before invoicing/settlement | An incurred cost without a supplier bill yet. |
| Failure Log | Failed-print material/time information | A failed print is not by itself a customer refund. |
| Job Costing | Print-job estimates and management details | Estimates do not create accounting sales or receipts. |
| Reports | Income/equity statements, aging, stock summaries | Calculated views are read-only; correct their source entries instead. |

## Add new filament

| Field | Meaning |
|---|---|
| Filament name / color | Exact new SKU to register, such as `PLA Matte Olive`; must not duplicate an existing SKU. |
| Description | Optional brand/finish/supplier description. |
| First movement date | Actual date of the opening balance or purchase. |
| First movement: Purchase / Opening | Purchase for a new acquisition; Opening for stock already held at the beginning. |
| Quantity (g) | Positive amount in grams, not number of spools. |
| Cost (EGP per gram) | Nonnegative unit cost. Convert known total cost divided by known grams before entering. |
| Source reference | Optional exact bill/receipt reference. |
| Notes | Optional context for that movement. |
| Add filament | Registers the SKU and first movement together after validation. A supplier bill/payment still belongs in its own ledger. |

## Antigravity chat

- **Draft entry:** starts from the overview text box. The assistant may ask for date, amount, ID, classification or another required fact.
- **Send arrow:** submits the current chat message. The UI shows work in progress and prevents normal duplicate submissions.
- **New chat:** starts a new transaction conversation. It does not undo an entry already saved.
- **Resume chat:** returns to the conversation already held by the page. It is not a permanent cross-device chat archive.
- **Confirmation:** a complete initial draft is summarized. Confirming it uses a short-lived server token; the unchanged confirmation skips another AGY call. Tokens expire after 15 minutes and are lost on restart.
- **Clarifications:** answer with real facts. After the assistant has enough information in later turns, the validated entry may save automatically. A clarification itself does not write.
- **Related step:** a distinct event, such as paying a bill after recording it, is offered separately. It is not silently added as another row.
- **Add new filament action:** an unknown SKU leads to the registration form instead of a guessed inventory row.
- **Saved result:** shows the sheet, row and fields changed. Only server success confirms persistence.
- **Errors:** auth, provider quota, timeouts, invalid JSON and connection failures are reported separately where possible. A connection badge alone does not guarantee the provider will answer.

Current request limits: 4,000 characters per chat turn, 18,000 total, up to 20 supplied turns with alternating roles; HTTP JSON request body is limited to 32,000 bytes. Model calls are serialized. The model/effort/timeout values are source constants in `agent_runner.py`, not `.env` options.

## Google Sheets synchronization

Enable both Drive API and Sheets API for a native workbook. `STUDIO_DRIVE_FILE_ID` accepts the native Sheet ID; `STUDIO_EXCEL_SYNC` retains its legacy configuration name. There is no manual sync button. With sync enabled, the worker attempts a merge every 60 seconds after the previous run completes. The notice reports errors or conflicts.

**Review conflicts** opens the conflicting row values. **Keep Dashboard version** selects the database row; **Keep Google Sheets version** selects the remote spreadsheet row. The choice covers the whole row, and a changed conflict requires a fresh review. **Close** dismisses the dialog without resolving remaining conflicts.

## Instagram test inbox (`/messages.html`)

The inbox has no main navigation button. Opening its URL uses the dashboard's authentication setting. This is a test integration, not proof of a fully connected live customer service account.

| Option | Effect |
|---|---|
| Automatic approved FAQs | Exact normalized matches can use the owner-approved answer. Live sending still requires every server gate. |
| Draft for review | Keeps proposed replies for owner review rather than automatically sending them. |
| Pause all replies | Stops delivery globally. |
| Apply | Saves the selected reply mode in the messaging database. |
| Refresh | Reloads inbox and conversation status. |
| Search | Filters the conversation list. |
| Approved automatic answers / Add question / Save | Edits exact FAQ question/answer pairs, up to 100 pairs and 2,000 characters per field. It is not a general document/RAG knowledge base. |
| Try a test conversation | Creates a simulated message. Simulated messages never contact Meta and cannot write accounting records. |
| Pause/resume conversation | Controls one thread and invalidates stale drafts when its state changes. |
| Link records | Associates exact supported business references with this customer; matching a name alone is insufficient. |
| Retry draft | Queues a new draft for current conversation context. |
| Approve / reject | Approves the current eligible text for the sending queue, or discards it. Approval does not bypass live-send checks. |
| Resolve uncertain delivery | Owner marks whether an ambiguous send actually arrived before another attempt. Avoids automatic duplicate sends. |

The implementation currently uses the Instagram Login send endpoint. Configure matching professional-account access and permissions. A Facebook Login token needs a different implementation; adding it to the same variable does not convert it. Incoming webhooks, account subscription and outgoing sends must be verified separately. Messaging cannot create accounting entries in this integration.

## FlowPlan codebase map

Open the separately bound port, normally `http://localhost:8766`. **Search** filters/highlights cards (the `/` shortcut focuses search). **Select a card** shows descriptions, files and dependencies. **Drag a card** changes its position. **Drag the canvas** pans. **+ / − / Fit** change zoom or reset the view. The inspector shows dependency links and file references; dragging positions persists in its JSON file. Additional plan/card/feedback mutations exist in the API but are not exposed as editor controls in this minimal web UI. These changes do not edit source files or accounting records. The graph is maintained explicitly; it is not an automatic AST analysis or a running upstream MCP service.

## Environment variables

Set values in the repository-root `.env`. Never paste filled values into documentation, command arguments, issue bodies or Git. `.env.example` contains placeholders only. Do not run unfiltered `docker compose config` or `docker inspect` in shared logs: they can print resolved credentials. Use `docker compose config --quiet` for validation.

### Dashboard, storage and network

| Variable | Default / example | Meaning |
|---|---|---|
| `STUDIO_REQUIRE_AUTH` | `true` in Compose | Refuses passwordless startup when true. To intentionally disable login, use false **and** an empty password. |
| `STUDIO_USERNAME` | `owner` | Basic-auth username. |
| `STUDIO_PASSWORD` | Empty placeholder | Secret. Any nonempty password activates Basic auth, even if `STUDIO_REQUIRE_AUTH=false`. Set a unique password for a new installation. |
| `STUDIO_DRIVE_FILE_ID` | Approved workbook ID in template | Required source workbook. The one-time importer checks the fixed approved ID; this is not an arbitrary workbook importer. |
| `STUDIO_DRIVE_SERVICE_ACCOUNT_B64` | Empty | Secret: base64 of the whole service-account JSON, parsed in memory. Required for initial import and enabled sync. |
| `STUDIO_EXCEL_SYNC` | `true` | Enables the background two-way merge. False permits an already initialized database to operate without Drive sync. |
| `STUDIO_ALLOWED_HOSTS` | `127.0.0.1:8765,localhost:8765` | Comma-separated HTTP Host values allowed on ordinary writes, including port when nonstandard. Add the deployed hostname. No spaces. |
| `STUDIO_ALLOWED_ORIGINS` | Local HTTP origins | Comma-separated full origins allowed on ordinary writes, including scheme and nonstandard port. Add the deployed HTTPS origin. No spaces. |
| `DASHBOARD_PORT` | `8765` | Host loopback port. Internal dashboard port stays 8765. Update local host/origin allowlists when changing this. |
| `FLOWPLAN_DASHBOARD_URL` | `http://localhost:8765/` | Destination for the map's Dashboard return link; set to the deployed URL for remote devices. |
| `FLOWPLAN_PORT` | `8766` | Host loopback port for the map. Container port stays 8766. |
| `STUDIO_DATA_DIR` | `./data` | Persistent accounting/inbox/backups directory. Relative to the Compose project. |
| `FLOWPLAN_DATA_DIR` | `./data/flowplan` | Dedicated map state directory; FlowPlan is not given the accounting data root. |
| `AGY_HOME_DIR` | `./agy-home` | Private provider sign-in/cache directory. Never commit or publish it. |

Internal/legacy variables are not additional root `.env` knobs in this Compose file: `STUDIO_DATABASE_PATH` is fixed to `/app/data/studio.sqlite3`; `STUDIO_HOST=0.0.0.0` and `STUDIO_PORT=8765` come from the dashboard image; `FLOWPLAN_STATE_PATH=/data/flowplan_state.json` is fixed in Compose. Change container wiring deliberately if changing these. Legacy `STUDIO_DRIVE_CREDENTIALS` file-path loading remains available in Python for old deployments, but the new Compose deployment neither sets it nor mounts a key file. `STUDIO_REQUIRE_DRIVE` was an unused setting and is no longer advertised.

### AGY and optional tunnel

| Variable | Default | Meaning |
|---|---|---|
| `INSTALL_AGY` | `true` | Build argument: install Google's CLI in the dashboard image. Set false and rebuild for an accounting-only deployment. Does not itself enable calls. |
| `AGY_ENABLED` | `false` | Runtime switch for AI drafting. Requires the installed CLI and completed provider sign-in. |
| `CLOUDFLARE_TUNNEL_TOKEN` | Empty | Secret for an existing remotely managed named tunnel. Used only by the optional cloudflared container, not the dashboard or AGY. |

### Instagram

| Variable | Default | Meaning |
|---|---|---|
| `INSTAGRAM_ACCOUNT_ID` | Empty | Connected professional account identifier; webhook and send routing must match it. |
| `INSTAGRAM_APP_ID` | Empty | App identifier retained for setup; currently not used to construct outgoing requests. |
| `INSTAGRAM_ACCESS_TOKEN` | Empty | Secret for the matching Instagram Login send API, with the required permissions. |
| `INSTAGRAM_APP_SECRET` | Empty | Secret used to verify incoming Meta webhook signatures. |
| `INSTAGRAM_VERIFY_TOKEN` | Empty | Owner-chosen secret that must match Meta's webhook verification field. |
| `INSTAGRAM_GRAPH_VERSION` | `v25.0` | Explicit Graph API version. Update only after checking compatibility. |
| `INSTAGRAM_LIVE_SEND` | `false` | Master gate for actual outbound messages. |
| `INSTAGRAM_TEST_RECIPIENT_IDS` | Empty | Comma-separated scoped recipient IDs. Current live sender refuses recipients outside this allowlist. |
| `INSTAGRAM_AI_AUTO_REPLY_TEST_ONLY` | `false` | Enables eligible AI replies to allowlisted test recipients, subject to live sending and inbox policy. Does not enable arbitrary customer outreach. |

### Docker commands and profiles

| Command | Purpose |
|---|---|
| `docker compose build dashboard flowplan` | Build the two application images. Source changes require a rebuild. |
| `sh scripts/prepare-volumes.sh` | Prepare writable bind-mount roots for container UID 1001. Requires built images. |
| `docker compose up -d dashboard flowplan` | Start/reconcile the two services. Changed runtime `.env` values require this command, not merely `restart`. |
| `docker compose ps` | Check status and health. |
| `docker compose logs --tail=50 dashboard` | Diagnose startup; review privately before sharing output. |
| `docker compose exec dashboard agy` | Interactive AGY sign-in inside the container. |
| `docker compose --profile tunnel up -d cloudflared` | Start optional Cloudflare HTTPS ingress after configuring its token and hostname. |
| `docker compose --profile test run --build --rm tests` | Unit/HTTP/integration tests in an isolated container with no live mounts or network. |
| `docker compose stop` | Stop services while keeping state. |
| `docker compose down` | Remove service containers/network; bind-mounted data remains. Do not delete state folders unless intentionally discarding records. |

No fixed container names are required. Use service names through `docker compose` so a second project can coexist with different host ports and state directories.
