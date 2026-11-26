# FlowPlan codebase map

The deployed graph is a separate Docker service on `http://localhost:8766`, not a dashboard tab. Its Python server and small browser frontend follow the card/dependency model of [Bariskau/flowplan](https://github.com/Bariskau/flowplan). This repository packages the custom web adapter; the upstream React/Tauri desktop app and its MCP server are not part of this deployment.

The initial Print Studio plan describes browser UI, HTTP routes, accounting rules, SQLite, Drive sync, AGY, deployment and tests. Arrows point from a component to its dependencies. Select a card for descriptions and files, drag cards to arrange them, drag the background to pan, and use search/zoom to navigate. Changes persist in `data/flowplan/flowplan_state.json` by default. The graph is edited explicitly, not regenerated automatically from source.

The FlowPlan container mounts only its own state directory and receives no accounting, Drive or AGY credentials. `FLOWPLAN_DASHBOARD_URL` configures its Dashboard return link. It has no application authentication; use loopback/private access or a separately protected ingress. See [deployment](SERVER_DEPLOYMENT.md) and [options](docs/OPTIONS.md).
