# Print Studio

A self-hosted accounting dashboard for a 3D printing studio, with a responsive PWA, SQLite records, two-way Google Drive Excel sync, an Antigravity entry assistant, and a separate interactive codebase map.

The dashboard is plain HTML/CSS/JavaScript with a Python HTTP backend. No Node build step is needed for the deployed application. All local services run with Docker Compose; no separate database server is needed.

## Documentation

- [Design document](docs/DESIGN.md): architecture, components, design choices, data flows, boundaries and limitations.
- [Options reference](docs/OPTIONS.md): every dashboard control, integration option, environment variable, and service command.
- [Performance review](docs/PERFORMANCE.md): measured bottlenecks, their causes, fixes and remaining limits.
- [Deployment guide](SERVER_DEPLOYMENT.md): fresh installation, migration, authentication, HTTPS, backup and recovery.
- [Workbook guide](WORKBOOK_GUIDE.md): business tables, fields, examples, AR and AP.
- [Database schema](docs/DATABASE.md): SQL tables, relationships and how to inspect them.
- [Database/Excel sync](DATABASE_AND_EXCEL_SYNC.md): merge rules and conflict handling.
- [FlowPlan](FLOWPLAN.md): the separate codebase map.
- [Testing](docs/TESTING.md): isolated unit, HTTP, browser and container checks.

## Start on another machine

Install Docker Engine with the Compose plugin, or Docker Desktop with Linux containers. Run the following from this repository's root in a POSIX terminal (Linux, macOS, or WSL):

```sh
git clone https://github.com/Taha1778/print-studio.git
cd print-studio
cp .env.example .env
chmod 600 .env
```

Fill in `.env`: set `STUDIO_PASSWORD`, and add the Google service-account credential. Share **only the approved workbook** with that account as an editor. The source workbook ID is already in the template. See the deployment guide for importing a downloaded credential without printing it.

```sh
docker compose build dashboard flowplan
sh scripts/prepare-volumes.sh
docker compose run --rm --no-deps --entrypoint python dashboard /app/studio/import_drive_to_sqlite.py
docker compose up -d dashboard flowplan
```

The one-time import refuses to overwrite an existing database. It downloads Excel into memory, verifies the imported cells and initializes SQLite. No separate `.xlsx` file is written on the server; the database does contain workbook template bytes for compatibility.

- Dashboard: <http://localhost:8765>
- Codebase map: <http://localhost:8766>

For AGY, sign in with `docker compose exec dashboard agy`, set `AGY_ENABLED=true` in `.env`, then run `docker compose up -d dashboard`. CLI sign-in is a separate prerequisite from the Drive key.

For HTTPS and PWA installation on other devices, follow the deployment guide. The optional `tunnel` profile runs Cloudflare in Docker. It requires a configured named tunnel; the repository does not include a tunnel token or a preconfigured public hostname.

## Important behavior

- Records save to SQLite; changes merge with the approved Drive workbook every 60 seconds. Conflicting rows require a choice in the UI.
- AI requests use the server's authenticated AGY CLI. The model drafts JSON; Python validates and saves. A complete first-turn proposal asks for confirmation; clarification flows can save once complete.
- Instagram webhooks and a test inbox exist, but successful live sending is **not established**. The sender currently implements the Instagram Login API path. A Facebook Login token is not interchangeable. See the options reference.
- Excel formulas are preserved, but Python/openpyxl is not an Excel calculation engine. Some reports depend on cached formula results.
- The PWA caches its shell, not `/api/` records. Offline accounting writes are not supported.
- Tested host: Linux x86-64. Docker makes the application portable; AGY availability on another CPU/OS still depends on Google's CLI support. `INSTALL_AGY=false` builds accounting without the CLI.

## Repository boundaries

Real `.env` files, credentials, AGY authentication state, databases, backups, Excel files and customer data are excluded from Git and the image build context. Copying this repository copies code, not live business records. Existing state can be migrated separately using the deployment guide.

The deployed FlowPlan adapter is included. Unused upstream desktop/React/Rust sources and the old messaging prototype are not needed to run this project and are not packaged.
