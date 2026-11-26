# Dashboard application

This directory contains the Python backend, workbook/SQLite adapters, AGY runner, messaging integration and browser PWA assets.

Start with the [project README](../README.md). The current references are the [design document](../docs/DESIGN.md), [options guide](../docs/OPTIONS.md), [database schema](../docs/DATABASE.md) and [Docker deployment guide](../SERVER_DEPLOYMENT.md).

Use Docker Compose from the repository root. The active store is SQLite, with optional two-way sync to the approved Drive Excel workbook. No standalone `.xlsx` file or credential is included in this directory. AGY runs as a restricted subprocess using the context supplied by the server. Successful live Instagram sending is not established.
