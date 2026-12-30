# Database and Google Sheets sync

SQLite is the dashboard's active store. The configured shared workbook is now native Google Sheets. Dashboard edits save to SQLite first, then merge with the Sheet. Direct Sheet edits flow back into SQLite. The worker waits 60 seconds after each completed attempt. Legacy Drive XLSX files remain supported by the adapter.

Native reads export XLSX into memory for compatibility with the existing accounting code. Native writes patch only changed cells using Sheets batchUpdate, preserve existing layout and update changed named ranges such as SkuList. The native document is never replaced during normal sync. Enable both Drive and Sheets APIs in the service-account project, share only the approved Sheet with the backend account as editor, and set its ID in STUDIO_DRIVE_FILE_ID. STUDIO_EXCEL_SYNC retains its legacy name.

The sync compares each row against the last common version. Independent changes merge; detected conflicting rows wait for **Keep Dashboard version** or **Keep Google Sheets version**. A changed conflict requires a fresh choice. Unsupported sheet/merge changes or new unmatched formats require manual reconciliation. The wire conflict key remains `excel` for compatibility.

Version checks refuse known stale uploads. The final Google version check and Sheets write are not an atomic compare-and-swap with simultaneous Google UI edits; same-cell changes in that small window can still race. Targeted patches protect unrelated cells. This sync is not an atomic customer stock-reservation mechanism.

Google Sheets calculates formulas. Successful native sync retains refreshed calculation caches in the SQLite template without creating a business edit when records are unchanged. Dashboard changes can show old report totals until the next successful recalculation/export. Excel export remains an in-memory XLSX download, not a manual sync action.

The database retains its existing WAL, audit and local snapshot behavior; this migration adds no new backup service. Existing records, external-contact order intake and persistent volumes remain in place. The one-time import still refuses to overwrite a database.

