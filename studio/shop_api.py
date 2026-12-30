"""Private customer-shop API. Separate from the owner's broad dashboard endpoints."""

from __future__ import annotations
from contextlib import contextmanager
import base64, datetime as dt, hashlib, hmac, json, os, re, secrets, smtplib, sqlite3, ssl, threading, time, urllib.request
from email.message import EmailMessage
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHashError

DAY = 86400
PASSWORD_LIMIT = threading.BoundedSemaphore(2)
PASSWORDS = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
DUMMY_PASSWORD = PASSWORDS.hash(secrets.token_urlsafe(24))


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def uid():
    return secrets.token_urlsafe(18)


def now():
    return int(time.time())


def encoded(d):
    return json.dumps(d, separators=(",", ":"), sort_keys=True)


def print_presets():
    return json.loads(
        os.getenv(
            "SHOP_PRINT_PRESETS",
            '[{"id":"standard","name":"Standard"},{"id":"fine","name":"Fine Detail"},{"id":"strong","name":"Strong"}]',
        )
    )


def estimate_config(item, materials):
    """Only complete, current configurations are eligible for real slicing."""
    opts = item["options"]
    selected = opts.get("filaments", [])
    catalog = {m["id"]: m for m in materials}
    regions = [r["id"] for r in item["analysis"].get("sourceRegions", [])] or item[
        "analysis"
    ].get("sourceColors", [])
    if (
        item["state"] != "ready"
        or not selected
        or any(f not in catalog for f in selected)
    ):
        return None
    if regions and (
        set(opts.get("colorMap", {})) != set(regions)
        or any(opts["colorMap"][r] not in selected for r in regions)
    ):
        return None
    config = {
        "version": 1,
        "printer": "Bambu Lab A1 0.4 nozzle",
        "sha256": item["sha256"],
        "normalizerVersion": item["analysis"].get("normalizerVersion"),
        "quantity": item["quantity"],
        "options": opts,
        "materials": [catalog[f] for f in selected],
    }
    return digest(encoded(config)), config


class Problem(Exception):
    def __init__(self, code, message, status=400):
        self.code, self.message, self.status = code, message, status


class Store:
    def __init__(self, path, mail=None):
        self.path = str(path)
        self.mail = mail or send_mail
        self.limit_lock = threading.Lock()
        self.limits = {}
        with self.db() as db:
            db.executescript("""
CREATE TABLE IF NOT EXISTS shop_accounts(id TEXT PRIMARY KEY,email TEXT NOT NULL UNIQUE,name TEXT NOT NULL,method TEXT NOT NULL CHECK(method IN ('password','google')),password_hash TEXT,google_sub TEXT UNIQUE,verified INTEGER NOT NULL DEFAULT 0,state TEXT NOT NULL DEFAULT 'active',created INTEGER NOT NULL,customer_id INTEGER);
CREATE TABLE IF NOT EXISTS shop_sessions(hash TEXT PRIMARY KEY,account_id TEXT NOT NULL REFERENCES shop_accounts(id) ON DELETE CASCADE,created INTEGER NOT NULL,expires INTEGER NOT NULL,reauth INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS shop_tokens(hash TEXT PRIMARY KEY,account_id TEXT NOT NULL REFERENCES shop_accounts(id) ON DELETE CASCADE,purpose TEXT NOT NULL,expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS shop_drafts(id TEXT PRIMARY KEY,account_id TEXT NOT NULL REFERENCES shop_accounts(id) ON DELETE CASCADE,revision INTEGER NOT NULL DEFAULT 1,state TEXT NOT NULL DEFAULT 'active',created INTEGER NOT NULL,expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS shop_items(id TEXT PRIMARY KEY,draft_id TEXT NOT NULL REFERENCES shop_drafts(id) ON DELETE CASCADE,name TEXT NOT NULL,format TEXT NOT NULL,bytes INTEGER NOT NULL DEFAULT 0,sha256 TEXT,state TEXT NOT NULL DEFAULT 'uploading',quantity INTEGER NOT NULL DEFAULT 1 CHECK(quantity BETWEEN 1 AND 5),options TEXT NOT NULL DEFAULT '{}',analysis TEXT NOT NULL DEFAULT '{}',approval TEXT,error TEXT,created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS shop_jobs(id TEXT PRIMARY KEY,item_id TEXT NOT NULL UNIQUE REFERENCES shop_items(id) ON DELETE CASCADE,state TEXT NOT NULL DEFAULT 'queued',lease INTEGER NOT NULL DEFAULT 0,attempts INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS shop_estimates(item_id TEXT PRIMARY KEY REFERENCES shop_items(id) ON DELETE CASCADE,fingerprint TEXT NOT NULL,state TEXT NOT NULL,lease INTEGER NOT NULL DEFAULT 0,attempts INTEGER NOT NULL DEFAULT 0,result TEXT);
CREATE TABLE IF NOT EXISTS shop_addresses(id TEXT PRIMARY KEY,account_id TEXT NOT NULL REFERENCES shop_accounts(id) ON DELETE CASCADE,data TEXT NOT NULL,revision INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS shop_order_links(public_id TEXT PRIMARY KEY,order_id INTEGER NOT NULL UNIQUE,account_id TEXT NOT NULL REFERENCES shop_accounts(id),snapshot TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS shop_cancel_requests(id TEXT PRIMARY KEY,public_id TEXT NOT NULL UNIQUE REFERENCES shop_order_links(public_id),account_id TEXT NOT NULL REFERENCES shop_accounts(id),state TEXT NOT NULL DEFAULT 'pending',created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS shop_deletions(id TEXT PRIMARY KEY,account_id TEXT NOT NULL UNIQUE,created INTEGER NOT NULL,state TEXT NOT NULL DEFAULT 'pending');
CREATE INDEX IF NOT EXISTS shop_drafts_account ON shop_drafts(account_id);
CREATE INDEX IF NOT EXISTS shop_sessions_account ON shop_sessions(account_id);
""")

        with self.db() as db:
            if "quote_id" not in {
                r[1] for r in db.execute("PRAGMA table_info(shop_order_links)")
            }:
                db.execute("ALTER TABLE shop_order_links ADD COLUMN quote_id TEXT")
            db.executescript("""
CREATE UNIQUE INDEX IF NOT EXISTS shop_order_quote ON shop_order_links(quote_id);
CREATE TABLE IF NOT EXISTS shop_quotes(id TEXT PRIMARY KEY,account_id TEXT NOT NULL REFERENCES shop_accounts(id) ON DELETE CASCADE,draft_id TEXT NOT NULL,revision INTEGER NOT NULL,snapshot TEXT NOT NULL,expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS shop_reservations(id TEXT PRIMARY KEY,public_id TEXT NOT NULL REFERENCES shop_order_links(public_id) ON DELETE CASCADE,filament_id TEXT NOT NULL,milligrams INTEGER NOT NULL CHECK(milligrams>0),state TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS shop_idempotency(account_id TEXT NOT NULL REFERENCES shop_accounts(id) ON DELETE CASCADE,key TEXT NOT NULL,request_hash TEXT NOT NULL,result TEXT NOT NULL,PRIMARY KEY(account_id,key));
CREATE TABLE IF NOT EXISTS shop_order_notifications(id TEXT PRIMARY KEY,public_id TEXT NOT NULL REFERENCES shop_order_links(public_id) ON DELETE CASCADE,kind TEXT NOT NULL,state TEXT NOT NULL,created INTEGER NOT NULL);
""")

        with self.db() as db:
            if "consumed_mg" not in {
                r[1] for r in db.execute("PRAGMA table_info(shop_reservations)")
            }:
                db.execute(
                    "ALTER TABLE shop_reservations ADD COLUMN consumed_mg INTEGER NOT NULL DEFAULT 0"
                )

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def throttle(self, key, maximum=12, window=900):
        with self.limit_lock:
            stamp = now()
            old = self.limits.get(key, [])
            old = [v for v in old if v > stamp - window]
            if len(old) >= maximum:
                raise Problem(
                    "RATE_LIMIT", "Too many attempts. Please try again later.", 429
                )
            self.limits[key] = old + [stamp]
            if len(self.limits) > 10000:
                self.limits = {
                    k: v for k, v in self.limits.items() if v and v[-1] > stamp - window
                }

    def account(self, token):
        with self.db() as db:
            r = db.execute(
                "SELECT a.*,s.reauth,s.expires FROM shop_sessions s JOIN shop_accounts a ON a.id=s.account_id WHERE s.hash=? AND s.expires>? AND a.state='active'",
                (digest(token), now()),
            ).fetchone()
        if not r:
            raise Problem("SIGN_IN", "Please sign in to continue.", 401)
        if not r["verified"]:
            raise Problem(
                "VERIFY_EMAIL", "Verify your email before entering the shop.", 403
            )
        return dict(r)

    def password_hash(self, password):
        with PASSWORD_LIMIT:
            return PASSWORDS.hash(password)

    def password_verify(self, hashed, password):
        with PASSWORD_LIMIT:
            return PASSWORDS.verify(hashed, password)

    def session(self, account_id):
        token = secrets.token_urlsafe(32)
        with self.db() as db:
            db.execute(
                "INSERT INTO shop_sessions VALUES(?,?,?,?,?)",
                (digest(token), account_id, now(), now() + 30 * DAY, now()),
            )
        return {"token": token, "expiresAt": now() + 30 * DAY}

    def token(self, account_id, purpose, seconds):
        token = secrets.token_urlsafe(32)
        with self.db() as db:
            db.execute(
                "DELETE FROM shop_tokens WHERE account_id=? AND purpose=?",
                (account_id, purpose),
            )
            db.execute(
                "INSERT INTO shop_tokens VALUES(?,?,?,?)",
                (digest(token), account_id, purpose, now() + seconds),
            )
        return token

    def draft(self, account_id, ident):
        with self.db() as db:
            r = db.execute(
                "SELECT * FROM shop_drafts WHERE id=? AND account_id=? AND state IN ('active','placed')",
                (ident, account_id),
            ).fetchone()
        if not r:
            raise Problem("NOT_FOUND", "This draft could not be found.", 404)
        if r["state"] == "active" and r["expires"] <= now():
            raise Problem("EXPIRED", "This draft has expired.", 410)
        d = dict(r)
        if d["state"] == "placed":
            with self.db() as db:
                order = db.execute(
                    "SELECT o.id,o.status FROM shop_order_links l JOIN orders o ON o.id=l.order_id WHERE l.account_id=? AND json_extract(l.snapshot,'$.draftId')=?",
                    (account_id, ident),
                ).fetchone()
                if order and order["status"] == "delivered":
                    completed = db.execute(
                        "SELECT max(at) FROM order_events WHERE order_id=? AND status='delivered'",
                        (order["id"],),
                    ).fetchone()[0]
                    if completed and completed + 90 * DAY <= now():
                        raise Problem(
                            "FILE_EXPIRED", "This original file has expired.", 410
                        )
                    if completed:
                        d["expires"] = int(completed) + 90 * DAY
        with self.db() as db:
            items = db.execute(
                "SELECT * FROM shop_items WHERE draft_id=? ORDER BY created,id",
                (ident,),
            ).fetchall()
        d["items"] = [
            {
                **dict(i),
                "options": json.loads(i["options"]),
                "analysis": json.loads(i["analysis"]),
                "approval": json.loads(i["approval"]) if i["approval"] else None,
            }
            for i in items
        ]
        materials = self.materials()
        with self.db() as db:
            for item in d["items"]:
                config = estimate_config(item, materials)
                row = db.execute(
                    "SELECT * FROM shop_estimates WHERE item_id=?", (item["id"],)
                ).fetchone()
                item["estimate"] = (
                    {
                        "state": row["state"],
                        **(json.loads(row["result"]) if row["result"] else {}),
                    }
                    if config and row and row["fingerprint"] == config[0]
                    else {"state": "pending" if config else "choose_options"}
                )
        return d

    def mutate_draft(self, db, ident, revision):
        if revision is None:
            raise Problem(
                "REVISION_REQUIRED", "Refresh this draft before changing it.", 409
            )
        changed = db.execute(
            "UPDATE shop_drafts SET revision=revision+1 WHERE id=? AND revision=? AND state='active' AND expires>?",
            (ident, int(revision), now()),
        ).rowcount
        if not changed:
            raise Problem(
                "REVISION_CONFLICT",
                "This draft changed in another window. Refresh and try again.",
                409,
            )

    def test_materials(self):
        configured = os.getenv("SHOP_TEST_FILAMENT_CATALOG")
        if configured is not None:
            return json.loads(configured)
        path = Path(self.path).with_name("shop-test-filaments.json")
        return json.loads(path.read_text()) if path.is_file() else []

    def materials(self):
        test_catalog = self.test_materials()
        if test_catalog:
            return [{**m, "testOnly": True} for m in test_catalog]
        try:
            catalog = json.loads(os.getenv("SHOP_FILAMENT_CATALOG", "[]"))
        except ValueError:
            catalog = []
        if not catalog:
            return []
        import sys

        sys.path.insert(0, str(Path(__file__).parent))
        from sqlite_workbook import decode

        with self.db() as db:
            sync = db.execute(
                "SELECT last_sync,error,conflicts FROM sync_state WHERE id=1"
            ).fetchone()
            if (
                not sync
                or sync["error"]
                or json.loads(sync["conflicts"])
                or not sync["last_sync"]
                or dt.datetime.now(dt.timezone.utc).timestamp()
                - dt.datetime.fromisoformat(sync["last_sync"]).timestamp()
                > 180
            ):
                return []
        totals = self.stock_levels()
        result = []
        for m in catalog:
            if not all(
                k in m for k in ("id", "sku", "material", "color", "hex", "bufferGrams")
            ) or not re.fullmatch(r"#[0-9a-fA-F]{6}", m["hex"]):
                continue
            if totals.get(m["sku"], 0) > max(0, float(m.get("bufferGrams", 0))):
                result.append(
                    {k: m[k] for k in ("id", "sku", "material", "color", "hex")}
                )
        return result

    def dispatch(self, method, path, body, session="", revision=None, client=""):
        parts = [p for p in path.strip("/").split("/") if p]
        if parts == ["health"]:
            return {"status": "ok"}
        if parts == ["capabilities"]:
            return {
                "google": bool(os.getenv("SHOP_GOOGLE_CLIENT_ID")),
                "email": bool(os.getenv("SHOP_SMTP_HOST")),
                "pricing": bool(os.getenv("SHOP_PRICING_URL")),
                "cod": os.getenv("SHOP_COD_ENABLED", "").lower() == "true",
                "support": {
                    "instagram": os.getenv("SHOP_INSTAGRAM_URL", ""),
                    "whatsapp": os.getenv("SHOP_WHATSAPP_URL", ""),
                },
            }
        if parts and parts[0] == "auth":
            self.throttle("auth:" + client, 40)
            email = str(body.get("email", "")).strip().casefold()
            if len(email) > 254 or (
                email and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email)
            ):
                raise Problem("EMAIL", "Enter a valid email address.")
            if parts == ["auth", "register"] and method == "POST":
                if self.mail is send_mail and not os.getenv("SHOP_SMTP_HOST"):
                    raise Problem(
                        "EMAIL_UNAVAILABLE",
                        "Email registration is not available yet. Please try again later.",
                        503,
                    )
                password = body.get("password", "")
                name = str(body.get("name", "")).strip()
                if len(password) < 12 or len(password) > 128:
                    raise Problem(
                        "PASSWORD", "Use a password between 12 and 128 characters."
                    )
                if not name or len(name) > 100 or not email:
                    raise Problem("DETAILS", "Enter your name and email.")
                self.throttle("register:" + email, 5, 3600)
                with self.db() as db:
                    db.execute("BEGIN IMMEDIATE")
                    old = db.execute(
                        "SELECT id,method,verified,state FROM shop_accounts WHERE email=?",
                        (email,),
                    ).fetchone()
                    if old:
                        if (
                            old["method"] != "password"
                            or old["verified"]
                            or old["state"] != "active"
                        ):
                            return {
                                "message": "If this address can be registered, you will receive an email. Otherwise, use your original sign-in method."
                            }
                        self.throttle("resend:" + email, 3, 3600)
                        account_id = old["id"]
                    else:
                        account_id = uid()
                        db.execute(
                            "INSERT INTO shop_accounts(id,email,name,method,password_hash,created) VALUES(?,?,?,?,?,?)",
                            (
                                account_id,
                                email,
                                name,
                                "password",
                                self.password_hash(password),
                                now(),
                            ),
                        )
                token = self.token(account_id, "verify", DAY)
                self.mail(email, "verify", token)
                return {"message": "Check your email to verify your account."}
            if parts == ["auth", "login"] and method == "POST":
                self.throttle("login:" + email, 10)
                with self.db() as db:
                    row = db.execute(
                        "SELECT * FROM shop_accounts WHERE email=?", (email,)
                    ).fetchone()
                try:
                    valid = self.password_verify(
                        (
                            row["password_hash"]
                            if row and row["method"] == "password"
                            else DUMMY_PASSWORD
                        ),
                        body.get("password", ""),
                    )
                except (VerifyMismatchError, InvalidHashError, TypeError):
                    valid = False
                if not valid or not row or row["state"] != "active":
                    raise Problem(
                        "LOGIN_FAILED",
                        "We could not sign you in. Check your details or use your original sign-in method.",
                        401,
                    )
                if not row["verified"]:
                    raise Problem(
                        "VERIFY_EMAIL",
                        "Check your email and verify your account first.",
                        403,
                    )
                return self.session(row["id"])
            if (
                parts in (["auth", "resend"], ["auth", "reset-request"])
                and method == "POST"
            ):
                self.throttle("resend:" + email, 3, 3600)
                with self.db() as db:
                    r = db.execute(
                        "SELECT * FROM shop_accounts WHERE email=?", (email,)
                    ).fetchone()
                if r and r["state"] == "active":
                    if r["method"] == "google":
                        self.mail(email, "google", "")
                    elif parts[-1] == "resend" and not r["verified"]:
                        self.mail(email, "verify", self.token(r["id"], "verify", DAY))
                    elif parts[-1] == "reset-request":
                        self.mail(email, "reset", self.token(r["id"], "reset", 1800))
                return {
                    "message": "If this address is eligible, an email is on its way. Use the sign-in method you originally registered with."
                }
            if parts in (["auth", "verify"], ["auth", "reset"]) and method == "POST":
                purpose = parts[-1]
                token = body.get("token", "")
                password = body.get("password", "")
                if purpose == "reset" and not 12 <= len(password) <= 128:
                    raise Problem(
                        "PASSWORD", "Use a password between 12 and 128 characters."
                    )
                new_hash = self.password_hash(password) if purpose == "reset" else None
                with self.db() as db:
                    db.execute("BEGIN IMMEDIATE")
                    r = db.execute(
                        "SELECT * FROM shop_tokens WHERE hash=? AND purpose=? AND expires>?",
                        (digest(token), purpose, now()),
                    ).fetchone()
                    if not r:
                        raise Problem(
                            "TOKEN_EXPIRED",
                            "This link has expired or has already been used. Request a new email.",
                            410,
                        )
                    db.execute("DELETE FROM shop_tokens WHERE hash=?", (digest(token),))
                    if purpose == "verify":
                        db.execute(
                            "UPDATE shop_accounts SET verified=1 WHERE id=?",
                            (r["account_id"],),
                        )
                    else:
                        db.execute(
                            "UPDATE shop_accounts SET password_hash=?,verified=1 WHERE id=? AND method='password'",
                            (new_hash, r["account_id"]),
                        )
                        db.execute(
                            "DELETE FROM shop_sessions WHERE account_id=?",
                            (r["account_id"],),
                        )
                return {
                    "message": (
                        "Email verified. You can sign in now."
                        if purpose == "verify"
                        else "Password updated. Sign in with your new password."
                    )
                }
            if parts == ["auth", "google"] and method == "POST":
                if not os.getenv("SHOP_GOOGLE_CLIENT_ID"):
                    raise Problem(
                        "GOOGLE_UNAVAILABLE",
                        "Google sign-in is not available yet.",
                        503,
                    )
                from google.oauth2 import id_token
                from google.auth.transport.requests import Request

                try:
                    claims = id_token.verify_oauth2_token(
                        body.get("credential", ""),
                        Request(),
                        os.environ["SHOP_GOOGLE_CLIENT_ID"],
                    )
                    if (
                        claims.get("email_verified") is not True
                        or not hmac.compare_digest(
                            str(claims.get("nonce", "")), str(body.get("nonce", ""))
                        )
                        or not body.get("nonce")
                    ):
                        raise ValueError()
                except Exception:
                    raise Problem(
                        "GOOGLE_FAILED",
                        "Google sign-in could not be verified. Please try again.",
                        401,
                    )
                email = claims["email"].strip().casefold()
                with self.db() as db:
                    db.execute("BEGIN IMMEDIATE")
                    r = db.execute(
                        "SELECT * FROM shop_accounts WHERE google_sub=? OR email=?",
                        (claims["sub"], email),
                    ).fetchone()
                    if r and (
                        r["method"] != "google" or r["google_sub"] != claims["sub"]
                    ):
                        raise Problem(
                            "ORIGINAL_METHOD",
                            "This email uses a different sign-in method. Please use that original method.",
                            409,
                        )
                    if r and r["state"] != "active":
                        raise Problem("DELETING", "This account is being deleted.", 409)
                    account_id = r["id"] if r else uid()
                    if not r:
                        db.execute(
                            "INSERT INTO shop_accounts(id,email,name,method,google_sub,verified,created) VALUES(?,?,?,?,?,1,?)",
                            (
                                account_id,
                                email,
                                claims.get("name", "Customer")[:100],
                                "google",
                                claims["sub"],
                                now(),
                            ),
                        )
                return self.session(account_id)
            raise Problem("NOT_FOUND", "Not found.", 404)
        if parts and parts[0] == "worker":
            return self.worker(method, parts[1:], body)
        a = self.account(session)
        account_id = a["id"]
        if parts == ["session"]:
            if method == "DELETE":
                with self.db() as db:
                    db.execute(
                        "DELETE FROM shop_sessions WHERE hash=?", (digest(session),)
                    )
                return {"ok": True}
            return {
                "id": account_id,
                "email": a["email"],
                "name": a["name"],
                "method": a["method"],
                "expiresAt": a["expires"],
            }
        if parts == ["materials"]:
            return {
                "materials": self.materials(),
                "presets": print_presets(),
            }
        if parts == ["drafts"]:
            if method == "GET":
                with self.db() as db:
                    rows = db.execute(
                        "SELECT d.*,count(i.id) count FROM shop_drafts d LEFT JOIN shop_items i ON i.draft_id=d.id WHERE d.account_id=? AND d.state='active' AND d.expires>? GROUP BY d.id ORDER BY d.created DESC LIMIT 100",
                        (account_id, now()),
                    ).fetchall()
                return [dict(r) for r in rows]
            if method == "POST":
                ident = uid()
                with self.db() as db:
                    db.execute(
                        "INSERT INTO shop_drafts(id,account_id,created,expires) VALUES(?,?,?,?)",
                        (ident, account_id, now(), now() + 90 * DAY),
                    )
                return self.draft(account_id, ident)
        if len(parts) >= 2 and parts[0] == "drafts":
            d = self.draft(account_id, parts[1])
            if d["state"] != "active" and method != "GET":
                raise Problem(
                    "ORDER_PLACED",
                    "This draft is already an order. Start a new print to make changes.",
                    409,
                )
            if len(parts) == 2:
                return d
            if parts[2] == "items":
                if len(parts) == 3 and method == "POST":
                    name = str(body.get("name", ""))[:200]
                    fmt = name.rsplit(".", 1)[-1].lower()
                    size = int(body.get("bytes", 0))
                    if fmt not in ("stl", "3mf"):
                        raise Problem("FILE_TYPE", "Choose an STL or 3MF file.", 422)
                    if size <= 0 or size > 100_000_000:
                        raise Problem(
                            "FILE_SIZE", "Each file must be no larger than 100 MB.", 413
                        )
                    ident = uid()
                    with self.db() as db:
                        db.execute("BEGIN IMMEDIATE")
                        self.mutate_draft(db, d["id"], revision)
                        if (
                            db.execute(
                                "SELECT count(*) FROM shop_items WHERE draft_id=?",
                                (d["id"],),
                            ).fetchone()[0]
                            >= 10
                        ):
                            raise Problem(
                                "FILE_COUNT",
                                "You can upload up to 10 models per order.",
                                422,
                            )
                        db.execute(
                            "INSERT INTO shop_items(id,draft_id,name,format,bytes,created) VALUES(?,?,?,?,?,?)",
                            (ident, d["id"], name, fmt, size, now()),
                        )
                    return self.draft(account_id, d["id"])
                item = (
                    next((i for i in d["items"] if i["id"] == parts[3]), None)
                    if len(parts) > 3
                    else None
                )
                if not item:
                    raise Problem("NOT_FOUND", "This model could not be found.", 404)
                if len(parts) == 5 and parts[4] == "file":
                    return {
                        "id": item["id"],
                        "format": item["format"],
                        "name": item["name"],
                        "bytes": item["bytes"],
                        "state": item["state"],
                        "draftExpires": d["expires"],
                    }
                if len(parts) == 5 and parts[4] == "uploaded" and method == "POST":
                    if not re.fullmatch(r"[0-9a-f]{64}", str(body.get("sha256", ""))):
                        raise Problem("DIGEST", "Upload could not be verified.")
                    with self.db() as db:
                        db.execute("BEGIN IMMEDIATE")
                        if item["state"] != "uploading":
                            raise Problem(
                                "UPLOADED", "This upload is already complete.", 409
                            )
                        if int(body.get("bytes", 0)) != item["bytes"]:
                            raise Problem(
                                "FILE_SIZE",
                                "The upload was incomplete. Please upload it again.",
                                422,
                            )
                        db.execute(
                            "UPDATE shop_items SET state='queued',sha256=? WHERE id=?",
                            (body["sha256"], item["id"]),
                        )
                        db.execute(
                            "INSERT INTO shop_jobs(id,item_id) VALUES(?,?)",
                            (uid(), item["id"]),
                        )
                        db.execute(
                            "UPDATE shop_drafts SET revision=revision+1 WHERE id=?",
                            (d["id"],),
                        )
                    return self.draft(account_id, d["id"])
                if len(parts) == 5 and parts[4] == "approval" and method == "POST":
                    mats = {m["id"] for m in self.materials()}
                    opts = item["options"]
                    mapping = opts.get("filaments", [])
                    if (
                        item["state"] != "ready"
                        or not mapping
                        or any(v not in mats for v in mapping)
                    ):
                        raise Problem(
                            "NOT_READY",
                            "Choose available print options before approving this model.",
                            422,
                        )
                    source_colors = [
                        r["id"] for r in item["analysis"].get("sourceRegions", [])
                    ] or item["analysis"].get("sourceColors", [])
                    if len(source_colors) > 1 and set(opts.get("colorMap", {})) != set(
                        source_colors
                    ):
                        raise Problem(
                            "COLORS",
                            "Choose and review a filament for each original model color.",
                            422,
                        )
                    config = digest(
                        encoded(
                            {
                                "sha": item["sha256"],
                                "options": opts,
                                "unit": "cm" if item["format"] == "stl" else "declared",
                            }
                        )
                    )
                    if body.get("configHash") != config:
                        raise Problem(
                            "STALE_APPROVAL",
                            "This model changed. Review its latest colors.",
                            409,
                        )
                    with self.db() as db:
                        self.mutate_draft(db, d["id"], revision)
                        db.execute(
                            "UPDATE shop_items SET approval=? WHERE id=?",
                            (encoded({"configHash": config, "at": now()}), item["id"]),
                        )
                    return self.draft(account_id, d["id"])
                with self.db() as db:
                    self.mutate_draft(db, d["id"], revision)
                    if method == "DELETE":
                        db.execute("DELETE FROM shop_items WHERE id=?", (item["id"],))
                    elif method == "PATCH":
                        qty = body.get("quantity", item["quantity"])
                        opts = body.get("options", item["options"])
                        opts = {
                            k: v
                            for k, v in opts.items()
                            if k in ("preset", "filaments", "colorMap")
                        }
                        source_colors = [
                            r["id"] for r in item["analysis"].get("sourceRegions", [])
                        ] or item["analysis"].get("sourceColors", [])
                        mapping = opts.get("colorMap", {})
                        if len(source_colors) > 1:
                            if not isinstance(mapping, dict) or any(
                                k not in source_colors or not isinstance(v, str)
                                for k, v in mapping.items()
                            ):
                                raise Problem(
                                    "COLORS",
                                    "Choose a filament for each original model color.",
                                    422,
                                )
                            opts["filaments"] = sorted(set(mapping.values()))
                        elif len(opts.get("filaments", [])) > 1:
                            raise Problem(
                                "COLORS",
                                "Choose one filament for this single-color model.",
                                422,
                            )
                        if not isinstance(qty, int) or not 1 <= qty <= 5:
                            raise Problem(
                                "QUANTITY",
                                "Choose 1–5 copies. For more, contact us.",
                                422,
                            )
                        mats = {m["id"] for m in self.materials()}
                        presets = {p["id"] for p in print_presets()}
                        filaments = opts.get("filaments", [])
                        if len(filaments) > 4 or any(v not in mats for v in filaments):
                            raise Problem(
                                "COLORS",
                                "Choose up to four currently available filaments.",
                                422,
                            )
                        if opts.get("preset") and opts["preset"] not in presets:
                            raise Problem(
                                "PRESET", "Choose an available print preset.", 422
                            )
                        db.execute(
                            "UPDATE shop_items SET quantity=?,options=?,approval=CASE WHEN options=? THEN approval ELSE NULL END WHERE id=?",
                            (qty, encoded(opts), encoded(opts), item["id"]),
                        )
                    else:
                        raise Problem("METHOD", "Method not allowed.", 405)
                return self.draft(account_id, d["id"])
        if parts == ["addresses"]:
            with self.db() as db:
                if method == "GET":
                    return [
                        dict(r) | {"data": json.loads(r["data"])}
                        for r in db.execute(
                            "SELECT * FROM shop_addresses WHERE account_id=?",
                            (account_id,),
                        )
                    ]
                if method == "POST":
                    required = (
                        "fullName",
                        "phone",
                        "governorate",
                        "city",
                        "street",
                        "building",
                    )
                    if any(
                        not str(body.get(k, "")).strip() or len(str(body[k])) > 200
                        for k in required
                    ):
                        raise Problem(
                            "ADDRESS", "Complete all required delivery fields.", 422
                        )
                    if not re.fullmatch(r"\+?[0-9 ()-]{8,20}", body["phone"]):
                        raise Problem(
                            "PHONE", "Enter a valid contact phone number.", 422
                        )
                    data = {
                        k: str(body.get(k, "")).strip()[:200]
                        for k in (*required, "apartment", "floor", "landmark")
                    }
                    ident = uid()
                    db.execute(
                        "INSERT INTO shop_addresses(id,account_id,data) VALUES(?,?,?)",
                        (ident, account_id, encoded(data)),
                    )
                    return {"id": ident, "data": data, "revision": 1}
        if len(parts) == 2 and parts[0] == "addresses" and method == "DELETE":
            with self.db() as db:
                db.execute(
                    "DELETE FROM shop_addresses WHERE id=? AND account_id=?",
                    (parts[1], account_id),
                )
            return {"ok": True}
        if parts == ["quotes"] and method == "POST":
            return self.quote(account_id, body)
        if parts == ["orders"] and method == "POST":
            return self.place_order(account_id, body)
        if parts == ["orders"] and method == "GET":
            with self.db() as db:
                rows = db.execute(
                    "SELECT l.public_id,l.snapshot,o.status,o.created,o.confirmation FROM shop_order_links l JOIN orders o ON o.id=l.order_id WHERE l.account_id=? ORDER BY o.created DESC LIMIT 100",
                    (account_id,),
                ).fetchall()
            return [dict(r) | {"snapshot": json.loads(r["snapshot"])} for r in rows]
        if (
            len(parts) == 3
            and parts[0] == "orders"
            and parts[2] == "cancel"
            and method == "POST"
        ):
            with self.db() as db:
                row = db.execute(
                    "SELECT l.*,o.status FROM shop_order_links l JOIN orders o ON o.id=l.order_id WHERE l.public_id=? AND l.account_id=?",
                    (parts[1], account_id),
                ).fetchone()
                if not row:
                    raise Problem("NOT_FOUND", "This order could not be found.", 404)
                if row["status"] in ("delivered", "cancelled"):
                    raise Problem(
                        "ORDER_FINAL", "This order is already completed.", 409
                    )
                db.execute(
                    "INSERT OR IGNORE INTO shop_cancel_requests VALUES(?,?,?,?,?)",
                    (uid(), parts[1], account_id, "pending", now()),
                )
            return {"message": "Your cancellation request has been sent for review."}
        if parts == ["account", "delete"] and method == "POST":
            if a["reauth"] < now() - 600:
                raise Problem(
                    "REAUTH", "Please sign in again before deleting your account.", 403
                )
            with self.db() as db:
                db.execute("BEGIN IMMEDIATE")
                active = db.execute(
                    "SELECT 1 FROM shop_order_links l JOIN orders o ON o.id=l.order_id WHERE l.account_id=? AND o.status NOT IN ('delivered','cancelled')",
                    (account_id,),
                ).fetchone()
                if active:
                    raise Problem(
                        "ACTIVE_ORDERS",
                        "Complete or cancel your ongoing orders before deleting your account.",
                        409,
                    )
                references = db.execute(
                    "SELECT 1 FROM shop_order_links l JOIN order_references r ON r.order_id=l.order_id WHERE l.account_id=? LIMIT 1",
                    (account_id,),
                ).fetchone()
                if references:
                    raise Problem(
                        "DELETION_UNAVAILABLE",
                        "Account deletion is temporarily unavailable while associated print records are being reconciled. Please try again later.",
                        503,
                    )
                db.execute(
                    "UPDATE shop_accounts SET state='deleting' WHERE id=?",
                    (account_id,),
                )
                db.execute(
                    "DELETE FROM shop_sessions WHERE account_id=?", (account_id,)
                )
                db.execute(
                    "INSERT OR IGNORE INTO shop_deletions VALUES(?,?,?,?)",
                    (uid(), account_id, now(), "pending"),
                )
            return {
                "message": "Deletion has started. Access is revoked while your files and associated records are removed."
            }
        raise Problem("NOT_FOUND", "Not found.", 404)

    def quote(self, account_id, body):
        if self.test_materials():
            raise Problem(
                "TEST_COLORS",
                "These colors are for preview testing only. Checkout is not available.",
                503,
            )
        d = self.draft(account_id, body.get("draftId", ""))
        if not d["items"] or any(
            i["state"] != "ready" or not i["approval"] for i in d["items"]
        ):
            raise Problem(
                "APPROVAL_REQUIRED", "Review and approve every model first.", 422
            )
        if any(not i["options"].get("preset") for i in d["items"]):
            raise Problem(
                "PRINT_OPTIONS_REQUIRED",
                "Choose print settings in Options before checkout.",
                422,
            )
        with self.db() as db:
            address = db.execute(
                "SELECT * FROM shop_addresses WHERE id=? AND account_id=?",
                (body.get("addressId"), account_id),
            ).fetchone()
        if not address:
            raise Problem(
                "ADDRESS_REQUIRED", "Choose a delivery address for this order.", 422
            )
        url = os.getenv("SHOP_PRICING_URL")
        if not url:
            raise Problem(
                "PRICING_UNAVAILABLE",
                "Online checkout is not available yet. Your draft is saved; contact us to arrange your print.",
                503,
            )
        request_body = {
            "draftId": d["id"],
            "revision": d["revision"],
            "items": [
                {
                    "id": i["id"],
                    "fileDigest": i["sha256"],
                    "fileId": i["id"],
                    "format": i["format"],
                    "sourceUnit": "millimeter" if i["format"] == "stl" else "declared",
                    "quantity": i["quantity"],
                    "options": i["options"],
                    "analysis": i["analysis"],
                }
                for i in d["items"]
            ],
            "address": json.loads(address["data"]),
            "promoCode": str(body.get("promoCode", ""))[:80],
        }
        try:
            request = urllib.request.Request(
                url,
                data=encoded(request_body).encode(),
                method="POST",
                headers={
                    "Content-Type": "application/json",
                    "Authorization": "Bearer " + os.getenv("SHOP_PRICING_KEY", ""),
                },
            )
            with urllib.request.urlopen(request, timeout=20) as response:
                raw = response.read(262145)
            if len(raw) > 262144:
                raise ValueError()
            q = json.loads(raw)
            if q.get("currency") != "EGP" or q.get("eligible") is not True:
                raise ValueError()
            expected = {i["id"] for i in d["items"]}
            if (
                len(q["items"]) != len(expected)
                or {i["id"] for i in q["items"]} != expected
            ):
                raise ValueError()
            for i in q["items"]:
                if (
                    type(i["amountPiastres"]) is not int
                    or i["amountPiastres"] < 0
                    or not i.get("filamentUsage")
                ):
                    raise ValueError()
                item = next(v for v in d["items"] if v["id"] == i["id"])
                selected = set(item["options"].get("filaments", []))
                if any(
                    u["filamentId"] not in selected
                    or type(u["milligrams"]) is not int
                    or u["milligrams"] <= 0
                    for u in i["filamentUsage"]
                ):
                    raise ValueError()
            for k in ("deliveryPiastres", "discountPiastres", "totalPiastres"):
                if type(q[k]) is not int or q[k] < 0:
                    raise ValueError()
            subtotal = sum(i["amountPiastres"] for i in q["items"])
            if (
                q["discountPiastres"] > subtotal
                or subtotal + q["deliveryPiastres"] - q["discountPiastres"]
                != q["totalPiastres"]
            ):
                raise ValueError()
        except Exception:
            raise Problem(
                "QUOTE_UNAVAILABLE",
                "We could not confirm your print price. Your draft is saved; please try again or contact us.",
                503,
            )
        ident = uid()
        snapshot = {
            "draft": d,
            "address": json.loads(address["data"]),
            "addressId": address["id"],
            "quote": q,
        }
        with self.db() as db:
            db.execute(
                "INSERT INTO shop_quotes VALUES(?,?,?,?,?,?)",
                (
                    ident,
                    account_id,
                    d["id"],
                    d["revision"],
                    encoded(snapshot),
                    now() + 300,
                ),
            )
        return {"id": ident, "expiresAt": now() + 300, **q}

    def place_order(self, account_id, body):
        if self.test_materials():
            raise Problem(
                "TEST_COLORS",
                "These colors are for preview testing only. Checkout is not available.",
                503,
            )
        if not os.getenv("SHOP_COD_ENABLED", "").lower() == "true":
            raise Problem(
                "CHECKOUT_UNAVAILABLE",
                "Online checkout is not available yet. Your draft is saved.",
                503,
            )
        key = str(body.get("idempotencyKey", ""))
        if not 16 <= len(key) <= 100:
            raise Problem(
                "IDEMPOTENCY_REQUIRED", "Refresh checkout and try again.", 409
            )
        signature = digest(
            encoded({k: v for k, v in body.items() if k != "idempotencyKey"})
        )
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT * FROM shop_idempotency WHERE account_id=? AND key=?",
                (account_id, key),
            ).fetchone()
            if existing:
                if existing["request_hash"] != signature:
                    raise Problem(
                        "IDEMPOTENCY_MISMATCH",
                        "This checkout request changed. Refresh and try again.",
                        409,
                    )
                return json.loads(existing["result"])
            a = db.execute(
                "SELECT * FROM shop_accounts WHERE id=? AND state='active'",
                (account_id,),
            ).fetchone()
            if not a:
                raise Problem("SIGN_IN", "Please sign in to continue.", 401)
            quote = db.execute(
                "SELECT * FROM shop_quotes WHERE id=? AND account_id=?",
                (body.get("quoteId"), account_id),
            ).fetchone()
            if not quote or quote["expires"] <= now():
                raise Problem(
                    "QUOTE_EXPIRED",
                    "Your quote expired. Please review the latest price.",
                    409,
                )
            already = db.execute(
                "SELECT public_id FROM shop_order_links WHERE quote_id=?",
                (quote["id"],),
            ).fetchone()
            if already:
                return {"id": already["public_id"]}
            d = self.draft(account_id, quote["draft_id"])
            if d["revision"] != quote["revision"] or any(
                not i["approval"] for i in d["items"]
            ):
                raise Problem(
                    "STALE_QUOTE",
                    "Your models changed. Review them and request a new quote.",
                    409,
                )
            snapshot = json.loads(quote["snapshot"])
            current_address = db.execute(
                "SELECT data FROM shop_addresses WHERE id=? AND account_id=?",
                (body.get("addressId"), account_id),
            ).fetchone()
            if (
                not current_address
                or json.loads(current_address["data"]) != snapshot["address"]
            ):
                raise Problem(
                    "STALE_ADDRESS",
                    "Your address changed. Review delivery and request a new quote.",
                    409,
                )
            if snapshot["addressId"] != body.get("addressId"):
                raise Problem(
                    "STALE_ADDRESS",
                    "Review your delivery address and request a new quote.",
                    409,
                )
            self.reconcile_reservations(db)
            materials = {m["id"]: m for m in self.materials()}
            needs = {}
            for i in snapshot["quote"]["items"]:
                for u in i["filamentUsage"]:
                    needs[u["filamentId"]] = (
                        needs.get(u["filamentId"], 0) + u["milligrams"]
                    )
            levels = self.stock_levels()
            catalog = {
                m["id"]: m for m in json.loads(os.getenv("SHOP_FILAMENT_CATALOG", "[]"))
            }
            for fid, quantity in needs.items():
                if (
                    fid not in materials
                    or fid not in catalog
                    or "bufferGrams" not in catalog[fid]
                ):
                    raise Problem(
                        "STOCK_CHANGED",
                        "A selected filament is no longer available. Please review your options.",
                        409,
                    )
                reserved = db.execute(
                    "SELECT coalesce(sum(milligrams-consumed_mg),0) FROM shop_reservations WHERE filament_id=? AND state='reserved'",
                    (fid,),
                ).fetchone()[0]
                available = (
                    round(levels.get(catalog[fid]["sku"], 0) * 1000)
                    - reserved
                    - round(float(catalog[fid]["bufferGrams"]) * 1000)
                )
                if quantity > available:
                    raise Problem(
                        "STOCK_CHANGED",
                        "There is not enough filament for this order. Please review your options.",
                        409,
                    )
            customer_id = a["customer_id"]
            if not customer_id:
                cursor = db.execute(
                    "INSERT INTO customers(identity_key,name,created) VALUES(?,?,?)",
                    ("website:" + account_id, a["name"], time.time()),
                )
                customer_id = cursor.lastrowid
                db.execute(
                    "UPDATE shop_accounts SET customer_id=? WHERE id=?",
                    (customer_id, account_id),
                )
            description = "; ".join(
                f"{i['name']} × {i['quantity']}" for i in d["items"]
            )[:2000]
            order = db.execute(
                "INSERT INTO orders(customer_id,description,status,created,confirmation) VALUES(?,?,'new',?,'confirmed')",
                (customer_id, description, time.time()),
            ).lastrowid
            public_id = f"ORD-{order:06d}"
            db.execute(
                "INSERT INTO order_events(order_id,status,at) VALUES(?,?,?)",
                (order, "new", time.time()),
            )
            snapshot["draftId"] = d["id"]
            db.execute(
                "INSERT INTO shop_order_links(public_id,order_id,account_id,snapshot,quote_id) VALUES(?,?,?,?,?)",
                (public_id, order, account_id, encoded(snapshot), quote["id"]),
            )
            for fid, quantity in needs.items():
                db.execute(
                    "INSERT INTO shop_reservations(id,public_id,filament_id,milligrams,state) VALUES(?,?,?,?,?)",
                    (uid(), public_id, fid, quantity, "reserved"),
                )
            db.execute(
                "UPDATE shop_drafts SET state='placed',revision=revision+1 WHERE id=?",
                (d["id"],),
            )
            result = {"id": public_id}
            db.execute(
                "INSERT INTO shop_idempotency VALUES(?,?,?,?)",
                (account_id, key, signature, encoded(result)),
            )
            db.execute(
                "INSERT INTO shop_order_notifications(id,public_id,kind,state,created) VALUES(?,?,?,?,?)",
                (uid(), public_id, "order_confirmed", "pending", now()),
            )
            return result

    def reconcile_reservations(self, db):
        db.execute(
            "UPDATE shop_reservations SET state='released' WHERE public_id IN (SELECT l.public_id FROM shop_order_links l JOIN orders o ON o.id=l.order_id WHERE o.status='cancelled')"
        )
        catalog = {
            m["id"]: m for m in json.loads(os.getenv("SHOP_FILAMENT_CATALOG", "[]"))
        }
        refs = {}
        for r in db.execute(
            "SELECT r.reference,l.public_id FROM order_references r JOIN shop_order_links l ON l.order_id=r.order_id"
        ):
            refs.setdefault(r["reference"], set()).add(r["public_id"])
        if not refs:
            return
        from sqlite_workbook import decode

        rows = {}
        for r in db.execute(
            "SELECT coordinate,value FROM cells WHERE sheet='Filament Inventory'"
        ):
            m = re.fullmatch(r"([A-Z]+)(\d+)", r["coordinate"])
            if m and 25 <= int(m[2]) <= 524:
                rows.setdefault(m[2], {})[m[1]] = decode(r["value"])
        used = {}
        for row in rows.values():
            if row.get("C") != "Used" or not isinstance(row.get("D"), (int, float)):
                continue
            orders = refs.get(str(row.get("G", "")), set()) | refs.get(
                str(row.get("H", "")), set()
            )
            for public in orders:
                used[(public, row.get("B"))] = used.get(
                    (public, row.get("B")), 0
                ) + max(0, round(row["D"] * 1000))
        for r in db.execute(
            "SELECT * FROM shop_reservations WHERE state='reserved'"
        ).fetchall():
            sku = catalog.get(r["filament_id"], {}).get("sku")
            consumed = min(r["milligrams"], used.get((r["public_id"], sku), 0))
            db.execute(
                "UPDATE shop_reservations SET consumed_mg=? WHERE id=?",
                (consumed, r["id"]),
            )

    def stock_levels(self):
        from sqlite_workbook import decode

        rows = {}
        with self.db() as db:
            for r in db.execute(
                "SELECT coordinate,value FROM cells WHERE sheet='Filament Inventory'"
            ):
                m = re.fullmatch(r"([A-Z]+)(\d+)", r["coordinate"])
                if m and 25 <= int(m[2]) <= 524:
                    rows.setdefault(m[2], {})[m[1]] = decode(r["value"])
        result = {}
        for row in rows.values():
            sku, kind, value = row.get("B"), row.get("C"), row.get("D")
            date = row.get("A")
            if isinstance(date, dt.datetime):
                date = date.date()
            if (
                not sku
                or not isinstance(value, (int, float))
                or not isinstance(date, dt.date)
                or date > dt.datetime.now(dt.timezone.utc).date()
            ):
                continue
            sign = (
                1
                if kind in ("Opening", "Purchase", "Adjustment In")
                else -1 if kind in ("Used", "Adjustment Out") else 0
            )
            result[sku] = result.get(sku, 0) + sign * float(value)
        return result

    def erase_account(self, db, account_id):
        tables = {
            r[0]
            for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if "shop_accounts" not in tables:
            return
        row = db.execute(
            "SELECT customer_id FROM shop_accounts WHERE id=?", (account_id,)
        ).fetchone()
        if "shop_order_links" in tables:
            orders = [
                r[0]
                for r in db.execute(
                    "SELECT order_id FROM shop_order_links WHERE account_id=?",
                    (account_id,),
                )
            ]
            db.execute(
                "DELETE FROM shop_cancel_requests WHERE account_id=?", (account_id,)
            )
            db.execute("DELETE FROM shop_order_links WHERE account_id=?", (account_id,))
            for order in orders:
                db.execute("DELETE FROM order_events WHERE order_id=?", (order,))
                db.execute("DELETE FROM order_references WHERE order_id=?", (order,))
                db.execute("DELETE FROM orders WHERE id=?", (order,))
        db.execute("DELETE FROM shop_accounts WHERE id=?", (account_id,))
        if row and row[0] and "customers" in tables:
            db.execute("DELETE FROM customer_accounts WHERE customer_id=?", (row[0],))
            db.execute(
                "DELETE FROM customers WHERE id=? AND identity_key=? AND NOT EXISTS(SELECT 1 FROM orders WHERE customer_id=?)",
                (row[0], "website:" + account_id, row[0]),
            )

    def worker(self, method, parts, body):
        if parts == ["estimate-claim"] and method == "POST":
            materials = self.materials()
            with self.db() as db:
                db.execute("BEGIN IMMEDIATE")
                rows = db.execute(
                    "SELECT i.* FROM shop_items i JOIN shop_drafts d ON d.id=i.draft_id JOIN shop_accounts a ON a.id=d.account_id WHERE i.state='ready' AND d.state='active' AND d.expires>? AND a.state='active' ORDER BY i.created",
                    (now(),),
                ).fetchall()
                for row in rows:
                    item = dict(row)
                    item["options"], item["analysis"] = json.loads(
                        row["options"]
                    ), json.loads(row["analysis"])
                    config = estimate_config(item, materials)
                    if not config:
                        continue
                    previous = db.execute(
                        "SELECT * FROM shop_estimates WHERE item_id=?", (item["id"],)
                    ).fetchone()
                    same = previous and previous["fingerprint"] == config[0]
                    if same and (
                        previous["state"] in ("ready", "unavailable")
                        or previous["lease"] > now()
                    ):
                        continue
                    attempts = previous["attempts"] + 1 if same else 1
                    if attempts > 2:
                        db.execute(
                            "UPDATE shop_estimates SET state='unavailable',lease=0 WHERE item_id=?",
                            (item["id"],),
                        )
                        continue
                    db.execute(
                        "INSERT OR REPLACE INTO shop_estimates VALUES(?,?,?,?,?,NULL)",
                        (item["id"], config[0], "processing", now() + 1200, attempts),
                    )
                    return {
                        "item": item,
                        "fingerprint": config[0],
                        "materials": config[1]["materials"],
                    }
            return None
        if len(parts) == 2 and parts[0] == "estimate-finish" and method == "POST":
            result = body.get("result", {})
            state = body.get("state")
            if state not in ("ready", "unavailable"):
                raise Problem("ESTIMATE", "Invalid estimate state.")
            if state == "ready":
                usage = result.get("filamentUsage", [])
                if (
                    not usage
                    or any(
                        type(u.get("milligrams")) is not int or u["milligrams"] <= 0
                        for u in usage
                    )
                    or result.get("totalMilligrams")
                    != sum(u["milligrams"] for u in usage)
                ):
                    raise Problem("ESTIMATE", "Invalid filament estimate.")
            with self.db() as db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute(
                    "SELECT i.* FROM shop_items i JOIN shop_drafts d ON d.id=i.draft_id JOIN shop_accounts a ON a.id=d.account_id WHERE i.id=? AND d.state='active' AND d.expires>? AND a.state='active'",
                    (parts[1], now()),
                ).fetchone()
                item = dict(row) if row else None
                if item:
                    item["options"], item["analysis"] = json.loads(
                        row["options"]
                    ), json.loads(row["analysis"])
                config = estimate_config(item, self.materials()) if item else None
                if not config or config[0] != body.get("fingerprint"):
                    return {"discarded": True}
                if state == "ready" and any(
                    u.get("filamentId") not in item["options"].get("filaments", [])
                    for u in result["filamentUsage"]
                ):
                    raise Problem("ESTIMATE", "Unexpected filament in estimate.")
                db.execute(
                    "UPDATE shop_estimates SET state=?,result=?,lease=0 WHERE item_id=? AND fingerprint=? AND state='processing'",
                    (state, encoded(result), parts[1], config[0]),
                )
                # Background metadata is not a customer configuration edit.
                # Advancing revision here races colour approval and option saves.
            return {"ok": True}
        if parts == ["deletions"] and method == "GET":
            with self.db() as db:
                rows = db.execute(
                    "SELECT * FROM shop_deletions WHERE state='pending'"
                ).fetchall()
                return [
                    dict(r)
                    | {
                        "files": [
                            i[0]
                            for i in db.execute(
                                "SELECT i.id FROM shop_items i JOIN shop_drafts d ON d.id=i.draft_id WHERE d.account_id=?",
                                (r["account_id"],),
                            )
                        ]
                    }
                    for r in rows
                ]
        if len(parts) == 2 and parts[0] == "deleted" and method == "POST":
            with self.db() as db:
                r = db.execute(
                    "SELECT * FROM shop_deletions WHERE id=? AND state='pending'",
                    (parts[1],),
                ).fetchone()
            if not r:
                raise Problem("NOT_FOUND", "Deletion task no longer exists.", 404)
            account_id = r["account_id"]
            # Scrub pre-existing private snapshots as well; no new backup mechanism is introduced.
            for file in (Path(self.path).parent / "backups").glob("studio-*.sqlite3"):
                with sqlite3.connect(file, timeout=30) as backup:
                    backup.execute("PRAGMA foreign_keys=ON")
                    backup.execute("PRAGMA secure_delete=ON")
                    self.erase_account(backup, account_id)
                    (
                        backup.execute(
                            "DELETE FROM shop_deletions WHERE account_id=?",
                            (account_id,),
                        )
                        if backup.execute(
                            "SELECT 1 FROM sqlite_master WHERE name='shop_deletions'"
                        ).fetchone()
                        else None
                    )
                    backup.commit()
            with self.db() as db:
                db.execute("PRAGMA secure_delete=ON")
                db.execute("BEGIN IMMEDIATE")
                self.erase_account(db, account_id)
                db.execute(
                    "DELETE FROM shop_deletions WHERE account_id=?", (account_id,)
                )
            return {"ok": True}
        if parts == ["claim"] and method == "POST":
            with self.db() as db:
                db.execute("BEGIN IMMEDIATE")
                exhausted = db.execute(
                    "SELECT j.id,j.item_id,i.draft_id FROM shop_jobs j JOIN shop_items i ON i.id=j.item_id WHERE j.state='running' AND j.lease<? AND j.attempts>=3",
                    (now(),),
                ).fetchall()
                for job in exhausted:
                    db.execute(
                        "UPDATE shop_jobs SET state='failed',lease=0 WHERE id=?",
                        (job["id"],),
                    )
                    db.execute(
                        "UPDATE shop_items SET state='failed',approval=NULL,error=? WHERE id=?",
                        (
                            "We could not finish checking this file. Please upload it again or contact us.",
                            job["item_id"],
                        ),
                    )
                for draft_id in {job["draft_id"] for job in exhausted}:
                    db.execute(
                        "UPDATE shop_drafts SET revision=revision+1 WHERE id=?",
                        (draft_id,),
                    )
                r = db.execute(
                    "SELECT j.*,i.format,i.bytes,i.sha256 FROM shop_jobs j JOIN shop_items i ON i.id=j.item_id JOIN shop_drafts d ON d.id=i.draft_id JOIN shop_accounts a ON a.id=d.account_id WHERE ((j.state='queued') OR (j.state='running' AND j.lease<?)) AND j.attempts<3 AND a.state='active' AND d.expires>? ORDER BY i.created LIMIT 1",
                    (now(), now()),
                ).fetchone()
                if not r:
                    return None
                db.execute(
                    "UPDATE shop_jobs SET state='running',lease=?,attempts=attempts+1 WHERE id=?",
                    (now() + 300, r["id"]),
                )
                db.execute(
                    "UPDATE shop_items SET state='processing' WHERE id=?",
                    (r["item_id"],),
                )
                return dict(r)
        if len(parts) == 2 and parts[0] == "finish" and method == "POST":
            state = body.get("state")
            analysis = body.get("analysis", {})
            error = body.get("error")
            if state not in ("ready", "rejected", "failed"):
                raise Problem("STATE", "Invalid processing result.")
            with self.db() as db:
                db.execute("BEGIN IMMEDIATE")
                r = db.execute(
                    "SELECT j.item_id,i.draft_id FROM shop_jobs j JOIN shop_items i ON i.id=j.item_id JOIN shop_drafts d ON d.id=i.draft_id JOIN shop_accounts a ON a.id=d.account_id WHERE j.id=? AND j.state='running' AND a.state='active' AND d.expires>?",
                    (parts[1], now()),
                ).fetchone()
                if not r:
                    raise Problem(
                        "STALE_JOB", "This processing job is no longer active.", 409
                    )
                db.execute(
                    "UPDATE shop_jobs SET state=?,lease=0 WHERE id=?", (state, parts[1])
                )
                db.execute(
                    "UPDATE shop_items SET state=?,analysis=?,error=? WHERE id=?",
                    (
                        state,
                        encoded(analysis),
                        str(error)[:400] if error else None,
                        r["item_id"],
                    ),
                )
                db.execute(
                    "UPDATE shop_drafts SET revision=revision+1 WHERE id=?",
                    (r["draft_id"],),
                )
            return {"ok": True}
        if parts == ["retained"] and method == "GET":
            with self.db() as db:
                db.execute(
                    "DELETE FROM shop_quotes WHERE draft_id IN (SELECT id FROM shop_drafts WHERE state='active' AND expires<=?)",
                    (now(),),
                )
                db.execute(
                    "DELETE FROM shop_drafts WHERE state='active' AND expires<=?",
                    (now(),),
                )
                db.execute("DELETE FROM shop_sessions WHERE expires<=?", (now(),))
                db.execute("DELETE FROM shop_tokens WHERE expires<=?", (now(),))
                rows = db.execute(
                    "SELECT i.id,d.id draft_id,d.state FROM shop_items i JOIN shop_drafts d ON d.id=i.draft_id WHERE (d.state='active' AND d.expires>?) OR d.state='placed'",
                    (now(),),
                ).fetchall()
                retained = []
                for r in rows:
                    if r["state"] == "placed":
                        order = db.execute(
                            "SELECT o.id,o.status FROM shop_order_links l JOIN orders o ON o.id=l.order_id WHERE json_extract(l.snapshot,'$.draftId')=?",
                            (r["draft_id"],),
                        ).fetchone()
                        if order and order["status"] == "delivered":
                            completed = db.execute(
                                "SELECT max(at) FROM order_events WHERE order_id=? AND status='delivered'",
                                (order["id"],),
                            ).fetchone()[0]
                            if completed and completed + 90 * DAY <= now():
                                continue
                    retained.append(r["id"])
                return retained
        raise Problem("NOT_FOUND", "Not found.", 404)


def send_mail(email, purpose, token):
    if not os.getenv("SHOP_SMTP_HOST"):
        raise Problem(
            "EMAIL_UNAVAILABLE",
            "We could not send the email right now. Please try again later.",
            503,
        )
    origin = os.environ["SHOP_PUBLIC_ORIGIN"].rstrip("/")
    link = (
        origin
        + ("/verify?token=" if purpose == "verify" else "/reset-password?token=")
        + token
    )
    message = EmailMessage()
    message["From"] = os.environ["SHOP_SMTP_FROM"]
    message["To"] = email
    message["Subject"] = {
        "verify": "Verify your Print Studio email",
        "reset": "Reset your Print Studio password",
        "google": "Your Print Studio sign-in method",
    }[purpose]
    message.set_content(
        "Use Google to sign in to your Print Studio account."
        if purpose == "google"
        else ("Verify your email" if purpose == "verify" else "Reset your password")
        + ":\n\n"
        + link
        + "\n\nIf you did not request this, you can ignore this email."
    )
    try:
        with smtplib.SMTP(
            os.environ["SHOP_SMTP_HOST"],
            int(os.getenv("SHOP_SMTP_PORT", "587")),
            timeout=20,
        ) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(os.environ["SHOP_SMTP_USER"], os.environ["SHOP_SMTP_PASSWORD"])
            smtp.send_message(message)
    except Exception:
        raise Problem(
            "EMAIL_UNAVAILABLE",
            "We could not send the email right now. Please try again later.",
            503,
        )


class Handler(BaseHTTPRequestHandler):
    # Send headers and body together: split writes wait ~40 ms for a delayed ACK in the SSH tunnel.
    wbufsize = 64 * 1024
    disable_nagle_algorithm = True
    store = None

    def log_message(self, *args):
        pass

    def do_GET(self):
        self.handle_request()

    def do_POST(self):
        self.handle_request()

    def do_PATCH(self):
        self.handle_request()

    def do_DELETE(self):
        self.handle_request()

    def handle_request(self):
        try:
            key = os.getenv(
                (
                    "SHOP_WORKER_KEY"
                    if self.path.startswith("/internal/shop/v1/worker/")
                    else "SHOP_SERVICE_KEY"
                ),
                "",
            )
            provided = self.headers.get("Authorization", "")
            if not key or not hmac.compare_digest(provided, "Bearer " + key):
                raise Problem("SERVICE_AUTH", "Unauthorized.", 401)
            if not self.path.startswith("/internal/shop/v1/"):
                raise Problem("NOT_FOUND", "Not found.", 404)
            length = int(self.headers.get("Content-Length", "0"))
            if length < 0 or length > 32768:
                raise Problem("BODY_SIZE", "Request is too large.", 413)
            body = json.loads(self.rfile.read(length)) if length else {}
            if not isinstance(body, dict):
                raise Problem("BODY", "Expected an object.")
            result = self.store.dispatch(
                self.command,
                self.path.split("?", 1)[0][len("/internal/shop/v1/") :],
                body,
                self.headers.get("X-Shop-Session", ""),
                self.headers.get("If-Match", "").strip('"') or None,
                self.headers.get("X-Shop-Client", "unknown"),
            )
            self.respond(200, {"data": result})
        except Problem as e:
            self.respond(e.status, {"error": {"code": e.code, "message": e.message}})
        except (ValueError, TypeError, KeyError, IndexError):
            self.respond(
                400,
                {
                    "error": {
                        "code": "INVALID_REQUEST",
                        "message": "Check the details and try again.",
                    }
                },
            )
        except Exception:
            self.respond(
                503,
                {
                    "error": {
                        "code": "SERVICE_UNAVAILABLE",
                        "message": "This service is temporarily unavailable. Your saved work is safe.",
                    }
                },
            )

    def respond(self, status, data):
        b = json.dumps(data, default=str).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


if __name__ == "__main__":
    if not os.getenv("SHOP_SERVICE_KEY"):
        raise SystemExit("SHOP_SERVICE_KEY is required")
    Handler.store = Store(os.environ["STUDIO_DATABASE_PATH"])
    from shop_notifications import Notifications

    notifications = Notifications(Handler.store.path)
    threading.Thread(
        target=notifications.run, daemon=True, name="shop-notifications"
    ).start()
    ThreadingHTTPServer(
        (os.getenv("SHOP_BIND", "127.0.0.1"), int(os.getenv("SHOP_PORT", "8767"))),
        Handler,
    ).serve_forever()
