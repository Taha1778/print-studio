"""Small persistent REST store used by the FlowPlan web board."""
import json
import os
import tempfile
import threading
import time
import uuid
from pathlib import Path

_lock = threading.RLock()
STORE_PATH = Path(os.getenv("FLOWPLAN_STATE_PATH", "/data/flowplan_state.json"))


def _id(prefix):
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _seed():
    cards = [
        ("browser", "Browser dashboard", "Responsive dashboard UI for reports, ledger tables, charts, and entry forms.", "planning", ["studio/public/index.html", "studio/public/app.js", "studio/public/style.css"], ["http"]),
        ("http", "HTTP server and access checks", "Serves the dashboard and routes its API requests through configured host and access checks.", "edit", ["studio/server.py"], ["accounting", "storage", "drive", "agent"]),
        ("accounting", "Accounting and workbook rules", "Reads workbook structure, computes reporting views, validates entries, and formats spreadsheet updates.", "edit", ["studio/server.py", "WORKBOOK_GUIDE.md"], ["storage", "workbook"]),
        ("storage", "SQLite records", "Persists server-side records used by dashboard views and entry workflows.", "edit", ["studio/sqlite_workbook.py", "data/studio.sqlite3"], []),
        ("drive", "Google Drive workbook sync", "Synchronizes the configured Drive workbook and local database, including conflict reporting and review.", "edit", ["studio/workbook_sync.py", "studio/drive_workbook.py"], ["storage", "workbook"]),
        ("agent", "Antigravity entry assistant", "Drafts a natural-language transaction as a validated workbook entry and saves complete entries through the server workflow.", "create", ["studio/agent_runner.py", "studio/AGY_ROLE_PROMPT.md"], ["accounting", "storage"]),
        ("deployment", "Container deployment", "Builds service images, injects environment configuration, and persists server state.", "planning", ["Dockerfile", "compose.yaml", ".env.example"], ["http", "storage", "browser"]),
        ("tests", "Backend and browser checks", "Covers accounting operations, Drive sync, AI workflows, access behavior, and responsive browser routes.", "test", ["tests/"], ["browser", "http", "accounting", "storage", "drive", "agent", "deployment"]),
        ("tailscale", "Private Tailscale access", "Publishes services through Tailscale Serve so they are reachable from tailnet devices.", "research", ["SERVER_DEPLOYMENT.md"], ["deployment"]),
        ("workbook", "Google Drive workbook", "The shared accounting workbook is the spreadsheet source synchronized with the server database.", "research", ["Drive workbook ID is configured in .env"], []),
    ]
    plan_id = "print-studio-architecture"
    steps = []
    positions = {}
    coords = [(0, 120), (300, 120), (600, 0), (600, 260), (900, 120), (900, 370), (1200, 0), (1200, 400), (1500, 0), (1200, 230)]
    for order, (key, title, description, kind, files, dependencies) in enumerate(cards):
        steps.append({"id": key, "title": title, "description": description, "type": kind,
                      "repo": "Print Studio", "files": files, "dependencies": dependencies,
                      "fileChanges": {}, "order": order})
        positions[key] = {"x": coords[order][0], "y": coords[order][1]}
    plan = {"id": plan_id, "title": "Print Studio — codebase map", "icon": "🖨️",
            "description": "A navigable map of the dashboard, HTTP and accounting services, SQLite and Google Drive data, Antigravity integration, tests, and Tailscale deployment. Each arrow points from a component to something it depends on.",
            "steps": steps, "createdAt": int(time.time() * 1000), "pinned": True}
    return {"plans": [plan], "feedbacks": [], "positions": {plan_id: positions}, "history": {}}


def _load():
    try:
        state = json.loads(STORE_PATH.read_text())
        if isinstance(state, dict) and isinstance(state.get("plans"), list):
            state.setdefault("feedbacks", [])
            state.setdefault("positions", {})
            state.setdefault("history", {})
            return state
    except (OSError, ValueError):
        pass
    return _seed()


_state = _load()


def _save():
    STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix="flowplan-", suffix=".json", dir=STORE_PATH.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(_state, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, STORE_PATH)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def state():
    with _lock:
        return {key: _state[key] for key in ("plans", "feedbacks", "positions")}


def handle(method, path, payload=None, query=None):
    """Return (status, data), for the FlowPlan-compatible REST endpoints."""
    payload = payload or {}
    query = query or {}
    parts = [part for part in path.split("/") if part]
    if parts[:2] == ["flowplan-api", "api"]:
        route = parts[2:]
    elif parts[:1] == ["api"]:
        route = parts[1:]
    else:
        return None
    with _lock:
        if method == "GET" and route == ["state"]:
            return 200, state()
        if method == "POST" and route == ["feedback"]:
            item = {"id": _id("fb"), "cardId": payload.get("cardId", ""), "type": payload.get("type", "question"),
                    "text": payload.get("text", ""), "answer": None, "timestamp": int(time.time() * 1000), "read": False,
                    "ownerUserId": payload.get("ownerUserId", ""), "ownerUsername": payload.get("ownerUsername", ""),
                    "ownerAvatarSeed": payload.get("ownerAvatarSeed", "")}
            _state["feedbacks"].append(item); _save(); return 200, {"id": item["id"]}
        if len(route) == 2 and route[0] == "feedback":
            feedback_id = route[1]
            if method == "DELETE":
                before = len(_state["feedbacks"])
                _state["feedbacks"] = [x for x in _state["feedbacks"] if x["id"] != feedback_id]
                if before == len(_state["feedbacks"]): return 404, {"error": "Feedback not found"}
                _save(); return 200, {"ok": True}
        if len(route) == 3 and route[0] == "feedback" and route[2] == "answer" and method == "POST":
            item = next((x for x in _state["feedbacks"] if x["id"] == route[1]), None)
            if not item: return 404, {"error": "Feedback not found"}
            item["answer"] = payload.get("answer", ""); item["read"] = True; _save(); return 200, {"ok": True}
        if method == "POST" and route == ["plans", "create"]:
            item = {"id": _id("plan"), "title": payload.get("title", "Untitled plan"), "icon": payload.get("icon", ""),
                    "description": payload.get("description", ""), "steps": [], "createdAt": int(time.time() * 1000), "pinned": False}
            _state["plans"].insert(0, item); _state["positions"][item["id"]] = {}; _save(); return 200, {"id": item["id"]}
        if method == "POST" and route == ["plans", "import"]:
            item = dict(payload); item["id"] = _id("plan"); item["createdAt"] = int(time.time() * 1000)
            item.setdefault("steps", []); _state["plans"].insert(0, item); _state["positions"][item["id"]] = {}; _save()
            return 200, {"id": item["id"], "title": item.get("title", "Imported plan")}
        if len(route) >= 2 and route[0] == "plans":
            plan_id = route[1]
            plan = next((x for x in _state["plans"] if x["id"] == plan_id), None)
            tail = route[2:]
            if plan is None: return 404, {"error": "Plan not found"}
            if method == "DELETE" and not tail:
                _state["plans"].remove(plan); _state["positions"].pop(plan_id, None); _save(); return 200, {"ok": True}
            if method == "POST" and tail == ["fork"]:
                item = json.loads(json.dumps(plan)); item["id"] = _id("plan"); item["title"] = payload.get("title") or f"{plan['title']} (copy)"
                item["createdAt"] = int(time.time() * 1000); _state["plans"].insert(0, item)
                _state["positions"][item["id"]] = json.loads(json.dumps(_state["positions"].get(plan_id, {}))); _save()
                return 200, {"id": item["id"], "title": item["title"]}
            if method == "POST" and tail == ["pin"]:
                plan["pinned"] = not plan.get("pinned", False); _save(); return 200, {"pinned": plan["pinned"]}
            if method == "POST" and tail == ["positions"]:
                _state["positions"][plan_id] = payload; _save(); return 200, {"ok": True}
            if tail == ["history"]:
                if method == "DELETE": _state["history"][plan_id] = []; _save(); return 200, {"ok": True}
                offset = int(query.get("offset", [0])[0]); limit = int(query.get("limit", [50])[0])
                entries = _state["history"].get(plan_id, [])
                return 200, {"planId": plan_id, "entries": entries[offset:offset + limit], "total": len(entries), "offset": offset, "limit": limit, "hasMore": False, "hasPrevious": offset > 0}
            if len(tail) == 1 and tail[0] == "cards" and method == "POST":
                card = dict(payload); card["id"] = card.get("id") or _id("card"); card.setdefault("order", len(plan["steps"]))
                card.setdefault("files", []); card.setdefault("dependencies", []); card.setdefault("fileChanges", {})
                plan["steps"].append(card); _save(); return 200, {"id": card["id"]}
            if len(tail) == 2 and tail[0] == "cards":
                card = next((x for x in plan["steps"] if x["id"] == tail[1]), None)
                if method == "POST" and card:
                    card.update(payload); _save(); return 200, {"ok": True}
                if method == "DELETE" and card:
                    plan["steps"].remove(card)
                    for candidate in plan["steps"]: candidate["dependencies"] = [d for d in candidate.get("dependencies", []) if d != tail[1]]
                    _save(); return 200, {"ok": True}
        return 404, {"error": "Unknown FlowPlan API route"}
