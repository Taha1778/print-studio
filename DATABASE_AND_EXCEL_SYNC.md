# Database and Excel sync

The server SQLite database is the dashboard's active store. It contains typed cell values, the workbook layout needed for export, versioned change history, and the last common sync point. The source Excel workbook stays in Google Drive. Dashboard edits save to SQLite first and sync to Drive every 60 seconds. Direct edits in Excel are imported on the same schedule.

The sync compares each workbook row against the last common version. Changes on one side flow to the other. If a row changed on both sides, the automatic sync pauses and the dashboard offers **Keep Dashboard version** or **Keep Excel version**. Choosing a version resolves only that row; remaining conflicts stay visible. Sheet names and workbook layout changes on both sides require manual reconciliation and stop the sync rather than risking records.

The database uses SQLite WAL, a transaction audit table, optimistic version checks, and private snapshots before writes and on startup. Snapshots are stored under `data/backups`; the initial snapshot and newest 30 are retained. The `data/` folder is a persistent Docker volume. Back it up off the server routinely. Excel export is available from the dashboard header.

The database import is one-time and refuses to overwrite an existing database. It reads only the configured approved Drive workbook and verifies all imported cells before service startup. Direct Excel edits are supported after import. Conflicting edits are never silently chosen.

The dashboard continues to use the workbook's existing formula sheets and layouts for reports. SQLite does not run Excel formula calculations; Excel recalculates formulas when the exported workbook is opened. The current dashboard also retains its existing cached-formula behavior.
