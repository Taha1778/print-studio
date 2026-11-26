# Portable deployment and operations

This guide supersedes the old Drive-only/server-specific instructions. Accounting now uses SQLite, with the approved Google Drive workbook synchronized every minute. See [design](docs/DESIGN.md) and [all options](docs/OPTIONS.md).

## 1. Prerequisites

Use Docker Engine with Compose v2 on Linux, or Docker Desktop with Linux containers on macOS/Windows (WSL terminal recommended). Git is needed to clone the private repository. No host Python/Node/database installation is required for normal operation.

The current deployment is tested on Linux x86-64. Base Python images are multi-architecture, but AGY's installer must support the target CPU. Set `INSTALL_AGY=false` if you need to run accounting before configuring a supported AI runtime. Initial builds need network access to the image registry, Python package index and Google's CLI installer.

Clone the repository into a directory owned by the operator. All following commands run from its root. Use `sudo docker` where required by your Docker installation.

## 2. Configure private environment values

```sh
cp .env.example .env
chmod 600 .env
```

Set a strong `STUDIO_PASSWORD`. The defaults require login and bind both application ports only to loopback. Put provider tokens and secrets only in ignored `.env` files, never in source or Dockerfiles. Preserve the approved `STUDIO_DRIVE_FILE_ID` from the template.

To place a downloaded Google service-account JSON into `.env` without printing the key, run the included helper using a temporary Python container. Substitute the path to the downloaded JSON; it is mounted read-only for this command only:

```sh
docker run --rm --user "$(id -u):$(id -g)" \
  -v "$PWD:/work" -w /work \
  -v /absolute/path/to/downloaded-key.json:/input/key.json:ro \
  python:3.12-slim-bookworm python scripts/set-drive-key.py /input/key.json
```

This writes `STUDIO_DRIVE_SERVICE_ACCOUNT_B64` in `.env` with private file permissions. Base64 is an encoding, not encryption. The dashboard decodes it directly in memory. Share only the approved workbook with that service account as an editor. Remove the downloaded JSON after verifying access, and keep the `.env` file in a secure backup.

The new Compose setup does not mount `secrets/` into the application. AGY receives neither this environment variable nor the application's other credentials. Its own provider-managed sign-in cache is stored separately in `agy-home/` and excluded from Git/builds.

## 3. Build, initialize and start

```sh
docker compose config --quiet
docker compose build dashboard flowplan
sh scripts/prepare-volumes.sh
docker compose run --rm --no-deps --entrypoint python dashboard /app/studio/import_drive_to_sqlite.py
docker compose up -d dashboard flowplan
docker compose ps
```

The preparation script sets only the mount-root ownership/permissions for container UID 1001. It does not modify existing transactions. Imported state copied from another machine must already be accessible to UID 1001 (see migration below).

Import is for a fresh database only. It reads the approved Drive workbook into memory, verifies all populated cells against the SQLite round trip and refuses to replace existing records. If you are restoring an existing database, skip import. Missing/invalid credentials or an inaccessible source fail the import; an empty substitute workbook is never created.

Open `http://localhost:8765` for the dashboard and `http://localhost:8766` for the map. The map has no application login; keep it private. Health checks:

```sh
curl --fail http://127.0.0.1:8765/healthz
curl --fail http://127.0.0.1:8766/healthz
```

A healthy HTTP process is not a guarantee that Drive sync or an AI provider request currently succeeds. Inspect the dashboard's connection/sync state as well.

## 4. Sign Antigravity in

```sh
docker compose exec dashboard agy
```

Complete the provider sign-in in that terminal. Set `AGY_ENABLED=true` in `.env`, then run:

```sh
docker compose up -d dashboard
```

Sign-in persists in the private mount. `accept-edits` is passed explicitly by the runner, along with tool-denying session settings, low reasoning effort and the configured source-code model choice. Test with a description missing an essential fact so verification asks a question rather than creating a real accounting entry.

## 5. Optional HTTPS through a Dockerized Cloudflare tunnel

Use an existing remotely managed **named tunnel** for a stable PWA/webhook address. Add its token to `CLOUDFLARE_TUNNEL_TOKEN` in `.env`. In that tunnel's public-hostname configuration, point your selected hostname to:

```text
http://dashboard:8765
```

`dashboard` is the Compose network service name. Add the public hostname to `STUDIO_ALLOWED_HOSTS` and its full HTTPS origin to `STUDIO_ALLOWED_ORIGINS`, retaining local entries. Optionally set `FLOWPLAN_DASHBOARD_URL` to that HTTPS dashboard address so the map's return link works from another device.

```sh
docker compose up -d dashboard flowplan
docker compose --profile tunnel up -d cloudflared
```

The container receives only its tunnel token. No token is passed as a command-line argument or baked into the image. The Cloudflare image is pinned to a multi-architecture manifest digest in Compose; update it deliberately after testing.

The tunnel profile is optional and is not started during normal `up -d`. It does not create a domain, tunnel account, access policy or Meta subscription. Keep an already working host tunnel running until the new hostname is verified; changing a quick-tunnel URL can break installed shortcuts and Meta callback configuration. This portability update does not move the existing public route automatically.

For private Tailscale access, the host may continue routing its local dashboard/map ports. Tailscale is an alternative host network boundary, not required to run this repository. No server hostname is hardcoded in the portable application.

## 6. PWA on phones, tablets and desktops

Use the stable HTTPS dashboard address. On iPhone/iPad, use the browser's Share/Add to Home Screen flow; on supported desktop browsers use the install-app action. The manifest requests standalone display and includes the printer icon. Installation behavior varies by browser/OS, so an OS-specific toggle is not assumed. Remove an old shortcut and reinstall if it retains a stale icon or opens the wrong URL.

The service worker caches shell assets but never `/api/` records. Offline viewing may show the shell with a connection error; saving requires the server. The mobile dock and visual-viewport chat layout are web implementations, not native UIKit controls.

## 7. Updates

Before an update, keep an off-host backup of state. Rebuild/recreate services after source or configuration changes:

```sh
docker compose build dashboard flowplan
docker compose up -d dashboard flowplan
```

Use `docker compose config --quiet`, not plain `config`, when validating in a shared terminal: expanded configuration contains secrets. Do not share raw container inspections or filled environment files. Changing `.env` requires container recreation through `up -d`; `restart` alone retains the old environment.

For tests, run the isolated test service:

```sh
docker compose --profile test run --build --rm tests
```

## 8. Backup, restore and machine migration

SQLite snapshots cover accounting only. For a consistent full migration:

1. Stop dashboard and FlowPlan so no worker writes during the copy: `docker compose stop dashboard flowplan`.
2. Securely copy `.env`, `data/` and `agy-home/` to the destination. Include SQLite `-wal`/`-shm` files if present. If custom mount paths are configured, copy those instead. These are sensitive state, not files to push to GitHub.
3. On the destination, retain the same UID permissions or set the **copied directories** recursively to UID/GID 1001. Run the volume preparation script for mount roots. Keep `.env` mode 600. Do not overwrite a running installation's data.
4. Build and start the destination without rerunning import. Re-sign AGY in if its provider requires it on the new host. Verify database, sync state and app access.
5. Move the stable ingress only after verification. Run one active sync writer; do not leave two copied databases independently syncing the same workbook.

To recover one accounting snapshot, stop the dashboard, preserve the full current data directory, and restore a chosen snapshot as `studio.sqlite3` in a clean destination. Avoid pairing a restored database with stale WAL files. Check its version and sync baseline before enabling sync, since restoring old data can conflict with current Excel changes. Keep the inbox separately if restoring accounting only.

Existing deployments with `data/flowplan_state.json` should move that file into `data/flowplan/flowplan_state.json` before starting the new Compose mount. No live accounting data is needed by FlowPlan.

## Troubleshooting

| Symptom | Check |
|---|---|
| Database not initialized | Perform the one-time approved Drive import, or restore an existing database. |
| Drive key/access error | Filled B64 variable, complete service-account JSON, enabled Drive API and workbook sharing. Never paste the key into diagnostics. |
| Permission denied in data/auth directory | Container UID 1001 must own or be able to write the mounted state. Run preparation after images build. |
| 401 page | Supply the configured username/password. Nonempty password enables auth even when the requirement flag is false. |
| Writes return 403 | Check the exact browser Host and Origin against the allowlists, especially after changing ports/hostnames. |
| Records work but Excel is behind | Review sync errors/conflicts. SQLite persists independently during transient Drive failures. |
| Reports blank after writes | Cached Excel formula results may be missing; use a calculation-capable spreadsheet client to recalculate. |
| AGY unavailable | Confirm CLI was installed, sign-in completed and `AGY_ENABLED=true`; inspect the specific UI error. |
| No Instagram reply | Verify the provider-specific token, account, permissions, webhook, allowed recipient, reply policy and live-send flags. A received webhook is not a send test. |
| Tunnel cannot reach service | Use internal `http://dashboard:8765`, not `localhost` inside cloudflared. |
| Browser still shows old UI | Close/reopen the installed PWA or refresh the browser; verify the current service-worker shell version. |
