import json
import os
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import flowplan_store


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory="/app/static", **kwargs)

    def reply(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if urlsplit(self.path).path == "/healthz":
            return self.reply(200, {"status": "ok"})
        parsed = urlsplit(self.path)
        if parsed.path == "/api/config":
            return self.reply(200, {"dashboardUrl": os.getenv("FLOWPLAN_DASHBOARD_URL", "http://localhost:8765/")})
        if parsed.path.startswith("/api/"):
            result = flowplan_store.handle("GET", parsed.path, query=parse_qs(parsed.query))
            if result is not None:
                return self.reply(*result)
        return super().do_GET()

    def _mutate(self, method):
        parsed = urlsplit(self.path)
        if not parsed.path.startswith("/api/"):
            return self.reply(404, {"error": "Unknown route"})
        if method == "POST" and self.headers.get_content_type() != "application/json":
            return self.reply(415, {"error": "Expected application/json"})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if method == "POST" and not 0 < size <= 32000:
                return self.reply(413, {"error": "Request is too large"})
            payload = json.loads(self.rfile.read(size)) if method == "POST" else None
            result = flowplan_store.handle(method, parsed.path, payload, parse_qs(parsed.query))
            if result is None:
                return self.reply(404, {"error": "Unknown route"})
            return self.reply(*result)
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            return self.reply(400, {"error": str(exc)})

    def do_POST(self):
        return self._mutate("POST")

    def do_DELETE(self):
        return self._mutate("DELETE")

    def log_message(self, fmt, *args):
        super().log_message(fmt, *args)


if __name__ == "__main__":
    port = int(os.getenv("FLOWPLAN_PORT", "8766"))
    print(f"FlowPlan web board listening on 0.0.0.0:{port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
