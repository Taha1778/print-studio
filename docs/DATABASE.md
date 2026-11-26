# Database schema and connections

The current system uses SQLite files. It is a workbook-compatible cell store, not a conventional normalized invoice/order database. All values and formulas retain their Excel coordinates so the workbook round-trips without rebuilding its layout.

## Accounting: `data/studio.sqlite3`

| SQL table | Columns and meaning |
|---|---|
| `workbook` | Singleton `id=1`; integer `version`; `template` workbook BLOB; original Drive `source_id`; `imported_at` timestamp. The template preserves Excel layout/validation/formulas and may retain imported formula caches. |
| `cells` | Composite primary key `(sheet, coordinate)`; `value` is typed JSON; `data_type` preserves the openpyxl cell kind. Examples of coordinates are `A7` and `D25`. |
| `audit` | `id`, resulting `version`, `changed_at`, `sheet`, `coordinate`, encoded `before_value` and `after_value` for each changed cell. |
| `sync_state` | Singleton `id=1`; `baseline` workbook BLOB; `last_sync`; safe `error`; JSON `conflicts` and `decisions` for the three-way merge. Created when sync is enabled. |

Dates/times use tagged JSON with ISO values. Other cell values use `{"type":"value","value":...}`. Formula strings are retained with their formula type; they are not evaluated by SQLite. The store uses WAL and checks versions inside write transactions.

## Messaging: `data/messages.sqlite3`

| SQL table | Purpose and relationships |
|---|---|
| `settings` | `key`/JSON `value`, including reply mode and approved FAQs. |
| `conversations` | `id`, `platform`, `customer_id` (unique pair), paused flag, linked-record JSON, revision and last inbound time. |
| `messages` | References a conversation; globally unique event ID, direction, body, platform timestamp, received time and processed flag. |
| `jobs` | One queued job per conversation; status, due time, attempts and safe error. |
| `replies` | Conversation/revision, text, status, reason, decision, creation time, approval flag, platform message ID and error. |
| `proposals` | Proposed business-event metadata linked to a reply, with payload, snapshot, evidence, status and result. Current dashboard refuses messaging accounting writes. |
| `audit` | Time, event, optional conversation reference and structured details for messaging actions. |

```mermaid
erDiagram
    conversations ||--o{ messages : contains
    conversations ||--o| jobs : queues
    conversations ||--o{ replies : drafts
    replies ||--o{ proposals : describes
    conversations ||--o{ audit : records
```

The two databases are separate. Customer links refer to validated workbook records rather than cross-file SQL foreign keys. FlowPlan uses a third persistence format: `data/flowplan/flowplan_state.json`, unrelated to financial tables.

## Inspect with DBCode or another SQLite client

Select **SQLite**, then **file** (not in-memory). On the host choose the absolute path to `data/studio.sqlite3` in this checkout. In the default server checkout that is `/home/ubuntu/print-studio/data/studio.sqlite3`. For inbox data select `messages.sqlite3` in the same directory. Use a remote VS Code/SSH window if the file is on the server; a laptop path cannot directly open a remote SQLite file.

Use read-only inspection for live data. Do not edit `cells` directly: that bypasses the application's version, audit, validation, cache and sync rules. Do not open the file over a network filesystem. A copied snapshot is safer for experiments.

Useful read-only queries:

```sql
SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name;
SELECT version, source_id, imported_at FROM workbook;
SELECT sheet, COUNT(*) AS populated_cells FROM cells GROUP BY sheet;
SELECT version, changed_at, sheet, coordinate FROM audit ORDER BY id DESC LIMIT 20;
```

Queries do not need a database username/password because SQLite access is controlled by filesystem permissions. Keep the database directory private. Use the dashboard's `entry()`/`SQLiteWorkbook.upload()` paths for application writes, not ad hoc SQL.

## Backup and restore

Startup and accounting writes create SQLite backup snapshots under `data/backups/`. The first and latest 30 snapshots are retained. These do not include inbox or FlowPlan data. For whole-system migration, stop the services and copy the entire state directories plus `.env` and the private AGY sign-in directory securely. Include WAL/SHM files if present. See [deployment](../SERVER_DEPLOYMENT.md).
