"""Durable milestone email and owner alerts. No customer details in push payloads."""

from contextlib import contextmanager
from email.message import EmailMessage
import base64
import hashlib
import json
import os
import secrets
import smtplib
import sqlite3
import ssl
import threading
import time
from urllib.parse import urlsplit


class GoneSubscription(Exception):
    pass


def push_configured():
    return bool(
        os.getenv("SHOP_VAPID_PRIVATE_KEY")
        and os.getenv("SHOP_VAPID_PUBLIC_KEY")
        and os.getenv("SHOP_VAPID_SUBJECT")
    )


def deliver_smtp(message):
    with smtplib.SMTP(
        os.environ["SHOP_SMTP_HOST"],
        int(os.getenv("SHOP_SMTP_PORT", "587")),
        timeout=20,
    ) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        smtp.login(os.environ["SHOP_SMTP_USER"], os.environ["SHOP_SMTP_PASSWORD"])
        smtp.send_message(message)


def deliver_push(subscription, payload):
    from pywebpush import webpush, WebPushException

    try:
        webpush(
            subscription_info=subscription,
            data=json.dumps(payload),
            vapid_private_key=os.environ["SHOP_VAPID_PRIVATE_KEY"],
            vapid_claims={"sub": os.environ["SHOP_VAPID_SUBJECT"]},
            ttl=3600,
            timeout=20,
        )
    except WebPushException as exc:
        if exc.response is not None and exc.response.status_code in (404, 410):
            raise GoneSubscription() from None
        raise


def validate_subscription(value):
    """Restrict outbound delivery to known browser push hosts, never arbitrary URLs."""
    if not isinstance(value, dict):
        raise ValueError("Invalid subscription.")
    endpoint = value.get("endpoint", "")
    if not isinstance(endpoint, str) or len(endpoint) > 4096:
        raise ValueError("Invalid subscription endpoint.")
    url = urlsplit(endpoint)
    hosts = {
        "fcm.googleapis.com",
        "updates.push.services.mozilla.com",
        "web.push.apple.com",
    }
    if (
        url.scheme != "https"
        or url.hostname not in hosts
        or url.port not in (None, 443)
        or url.username
        or url.password
        or url.fragment
    ):
        raise ValueError("Unsupported browser push service.")
    keys = value.get("keys", {})
    try:
        p256dh = keys["p256dh"]
        auth = keys["auth"]
        public = base64.urlsafe_b64decode(p256dh + "=" * (-len(p256dh) % 4))
        secret = base64.urlsafe_b64decode(auth + "=" * (-len(auth) % 4))
        if len(public) != 65 or public[0] != 4 or len(secret) != 16:
            raise ValueError()
    except (KeyError, TypeError, ValueError):
        raise ValueError("Invalid subscription keys.") from None
    return {"endpoint": endpoint, "keys": {"p256dh": p256dh, "auth": auth}}


class Notifications:
    def __init__(self, path, mail=None, push=None, clock=time.time):
        self.path = str(path)
        self.mail = mail or deliver_smtp
        self.push = push or deliver_push
        self.clock = clock
        self.stop = threading.Event()
        with self.db() as db:
            self.available = bool(
                db.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='shop_order_links'"
                ).fetchone()
            )
            if not self.available:
                return
            columns = {
                r[1] for r in db.execute("PRAGMA table_info(shop_order_notifications)")
            }
            for name, definition in [
                ("attempts", "INTEGER NOT NULL DEFAULT 0"),
                ("next_attempt", "INTEGER NOT NULL DEFAULT 0"),
                ("lease", "INTEGER NOT NULL DEFAULT 0"),
                ("claim", "TEXT"),
                ("last_error", "TEXT"),
            ]:
                if name not in columns:
                    db.execute(
                        f"ALTER TABLE shop_order_notifications ADD COLUMN {name} {definition}"
                    )
            db.execute(
                "DELETE FROM shop_order_notifications WHERE rowid NOT IN (SELECT min(rowid) FROM shop_order_notifications GROUP BY public_id,kind)"
            )
            db.executescript("""
CREATE UNIQUE INDEX IF NOT EXISTS shop_notification_once ON shop_order_notifications(public_id,kind);
CREATE TABLE IF NOT EXISTS shop_owner_alerts(id TEXT PRIMARY KEY,public_id TEXT NOT NULL REFERENCES shop_order_links(public_id) ON DELETE CASCADE,kind TEXT NOT NULL,created INTEGER NOT NULL,seen INTEGER NOT NULL DEFAULT 0,UNIQUE(public_id,kind));
CREATE TABLE IF NOT EXISTS shop_push_subscriptions(id TEXT PRIMARY KEY,subscription TEXT NOT NULL,created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS shop_push_order_devices(subscription_id TEXT PRIMARY KEY REFERENCES shop_push_subscriptions(id) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS shop_push_tests(subscription_id TEXT PRIMARY KEY REFERENCES shop_push_subscriptions(id) ON DELETE CASCADE,requested INTEGER NOT NULL,state TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS shop_push_deliveries(alert_id TEXT NOT NULL REFERENCES shop_owner_alerts(id) ON DELETE CASCADE,subscription_id TEXT NOT NULL REFERENCES shop_push_subscriptions(id) ON DELETE CASCADE,state TEXT NOT NULL DEFAULT 'pending',attempts INTEGER NOT NULL DEFAULT 0,next_attempt INTEGER NOT NULL DEFAULT 0,lease INTEGER NOT NULL DEFAULT 0,claim TEXT,last_error TEXT,PRIMARY KEY(alert_id,subscription_id));
""")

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

    def collect(self):
        if not self.available:
            return
        stamp = int(self.clock())
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            for row in db.execute(
                "SELECT DISTINCT l.public_id,e.status FROM shop_order_links l JOIN order_events e ON e.order_id=l.order_id JOIN shop_accounts a ON a.id=l.account_id WHERE a.state='active' AND e.status IN ('ready','out_for_shipment')"
            ).fetchall():
                db.execute(
                    "INSERT OR IGNORE INTO shop_order_notifications(id,public_id,kind,state,created) VALUES(?,?,?,'pending',?)",
                    (secrets.token_hex(16), row["public_id"], row["status"], stamp),
                )
            db.execute(
                "INSERT OR IGNORE INTO shop_owner_alerts(id,public_id,kind,created) SELECT 'order:'||l.public_id,l.public_id,'order_confirmed',o.created FROM shop_order_links l JOIN orders o ON o.id=l.order_id JOIN shop_accounts a ON a.id=l.account_id WHERE a.state='active'"
            )
            db.execute(
                "INSERT OR IGNORE INTO shop_owner_alerts(id,public_id,kind,created) SELECT 'cancel:'||c.public_id,c.public_id,'cancellation_requested',c.created FROM shop_cancel_requests c JOIN shop_accounts a ON a.id=c.account_id WHERE a.state='active'"
            )
            # Public test endpoints are temporary and never receive order updates.
            db.execute("DELETE FROM shop_push_subscriptions WHERE id IN "
                       "(SELECT subscription_id FROM shop_push_tests WHERE requested<?) "
                       "AND id NOT IN (SELECT subscription_id FROM shop_push_order_devices)", (stamp - 86400,))
            # Only events created after opt-in reach a device; earlier events stay in the inbox.
            db.execute(
                "INSERT OR IGNORE INTO shop_push_deliveries(alert_id,subscription_id) SELECT a.id,s.id FROM shop_owner_alerts a CROSS JOIN shop_push_subscriptions s JOIN shop_push_order_devices d ON d.subscription_id=s.id WHERE a.created>=s.created AND a.seen=0"
            )

    def inbox(self):
        if not self.available:
            return {"alerts": [], "unread": 0}
        with self.db() as db:
            alerts = [
                dict(r)
                for r in db.execute(
                    "SELECT id,public_id,kind,created,seen FROM shop_owner_alerts ORDER BY created DESC LIMIT 50"
                )
            ]
            unread = db.execute(
                "SELECT count(*) FROM shop_owner_alerts WHERE seen=0"
            ).fetchone()[0]
        return {"alerts": alerts, "unread": unread}

    def update_device(self, body, *, orders=False):
        """Only the owner dashboard can opt a browser into order delivery."""
        if not self.available:
            raise ValueError("Order notifications are unavailable.")
        subscription = validate_subscription(body.get("subscription"))
        ident = hashlib.sha256(subscription["endpoint"].encode()).hexdigest()
        action = body.get("action")
        now = int(self.clock())
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT s.subscription,d.subscription_id IS NOT NULL FROM shop_push_subscriptions s "
                "LEFT JOIN shop_push_order_devices d ON d.subscription_id=s.id WHERE s.id=?", (ident,)
            ).fetchone()
            registered = bool(row and json.loads(row[0]) == subscription and bool(row[1]) == orders)
            if action == "status":
                test = db.execute("SELECT state FROM shop_push_tests WHERE subscription_id=?", (ident,)).fetchone()
                return {"registered": registered, "test": test[0] if registered and test else None}
            if action == "subscribe" and not row:
                db.execute("INSERT INTO shop_push_subscriptions VALUES(?,?,?)",
                           (ident, json.dumps(subscription), now))
                if orders:
                    db.execute("INSERT INTO shop_push_order_devices VALUES(?)", (ident,))
            elif not registered:
                raise ValueError("Turn on notifications for this browser first.")
            if action == "unsubscribe":
                db.execute("DELETE FROM shop_push_subscriptions WHERE id=?", (ident,))
                return {"registered": False}
            if action not in ("subscribe", "test"):
                raise ValueError("Unknown notification action.")
            recent = db.execute("SELECT state FROM shop_push_tests WHERE subscription_id=? AND requested>?",
                                (ident, now - 10)).fetchone()
            if recent:
                return {"registered": True, "test": recent[0]}
            if not orders and db.execute("SELECT count(*) FROM shop_push_tests WHERE requested>?", (now-60,)).fetchone()[0] >= 6:
                raise ValueError("Please wait a minute before sending another test.")
            db.execute("INSERT OR REPLACE INTO shop_push_tests VALUES(?,?,'pending')", (ident, now))
            return {"registered": True, "test": "pending"}

    def deliver_test(self):
        if not self.available or (self.push is deliver_push and not push_configured()):
            return
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT t.subscription_id,t.requested,s.subscription FROM shop_push_tests t "
                "JOIN shop_push_subscriptions s ON t.subscription_id=s.id WHERE t.state='pending' LIMIT 1"
            ).fetchone()
            if not row:
                return
            db.execute("UPDATE shop_push_tests SET state='sending' WHERE subscription_id=?", (row[0],))
        try:
            self.push(json.loads(row[2]), {"kind": "test", "tag": "print-studio-test"})
            state = "sent"
        except GoneSubscription:
            state = "expired"
        except Exception:
            state = "failed"
        with self.db() as db:
            db.execute("UPDATE shop_push_tests SET state=? WHERE subscription_id=? AND requested=? AND state='sending'",
                       (state, row[0], row[1]))

    def owner_action(self, body):
        if not self.available:
            raise ValueError("Website alerts are not configured yet.")
        with self.db() as db:
            if body.get("action") == "seen":
                ids = body.get("ids")
                if (
                    not isinstance(ids, list)
                    or len(ids) > 50
                    or any(not isinstance(v, str) for v in ids)
                ):
                    raise ValueError("Choose alerts to mark read.")
                db.executemany(
                    "UPDATE shop_owner_alerts SET seen=1 WHERE id=?",
                    [(v,) for v in ids],
                )
            else:
                raise ValueError("Unknown notification action.")
        return self.inbox()

    def _claim(self, channel):
        stamp = int(self.clock())
        claim = secrets.token_hex(16)
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if channel == "email":
                row = db.execute(
                    "SELECT n.*,a.email,a.state AS account_state FROM shop_order_notifications n JOIN shop_order_links l ON l.public_id=n.public_id JOIN shop_accounts a ON a.id=l.account_id WHERE n.state IN ('pending','sending') AND n.next_attempt<=? AND n.lease<=? AND a.state='active' ORDER BY n.created LIMIT 1",
                    (stamp, stamp),
                ).fetchone()
                if row:
                    db.execute(
                        "UPDATE shop_order_notifications SET state='sending',lease=?,claim=?,attempts=attempts+1 WHERE id=?",
                        (stamp + 120, claim, row["id"]),
                    )
            else:
                row = db.execute(
                    "SELECT d.*,s.subscription FROM shop_push_deliveries d JOIN shop_push_subscriptions s ON s.id=d.subscription_id JOIN shop_owner_alerts a ON a.id=d.alert_id JOIN shop_order_links l ON l.public_id=a.public_id JOIN shop_accounts account ON account.id=l.account_id WHERE account.state='active' AND a.seen=0 AND d.state IN ('pending','sending') AND d.next_attempt<=? AND d.lease<=? ORDER BY d.rowid LIMIT 1",
                    (stamp, stamp),
                ).fetchone()
                if row:
                    db.execute(
                        "UPDATE shop_push_deliveries SET state='sending',lease=?,claim=?,attempts=attempts+1 WHERE alert_id=? AND subscription_id=?",
                        (stamp + 120, claim, row["alert_id"], row["subscription_id"]),
                    )
        return (dict(row), claim) if row else (None, None)

    def _finish(self, channel, row, claim, error=None):
        attempts = row["attempts"] + 1
        state = "sent" if error is None else ("failed" if attempts >= 10 else "pending")
        wait = min(21600, 60 * 2 ** min(attempts - 1, 9))
        with self.db() as db:
            if channel == "email":
                db.execute(
                    "UPDATE shop_order_notifications SET state=?,next_attempt=?,lease=0,claim=NULL,last_error=? WHERE id=? AND claim=?",
                    (state, int(self.clock()) + wait, error, row["id"], claim),
                )
            else:
                db.execute(
                    "UPDATE shop_push_deliveries SET state=?,next_attempt=?,lease=0,claim=NULL,last_error=? WHERE alert_id=? AND subscription_id=? AND claim=?",
                    (
                        state,
                        int(self.clock()) + wait,
                        error,
                        row["alert_id"],
                        row["subscription_id"],
                        claim,
                    ),
                )

    def deliver_one(self, channel):
        if not self.available:
            return False
        if (
            channel == "email"
            and self.mail is deliver_smtp
            and not os.getenv("SHOP_SMTP_HOST")
        ):
            return False
        if channel == "push" and self.push is deliver_push and not push_configured():
            return False
        row, claim = self._claim(channel)
        if row is None:
            return False
        try:
            if channel == "email":
                titles = {
                    "order_confirmed": "Your order is confirmed",
                    "ready": "Your print is ready",
                    "out_for_shipment": "Your order is out for shipment",
                }
                message = EmailMessage()
                message["From"] = os.getenv(
                    "SHOP_SMTP_FROM", "Print Studio <unconfigured@example.invalid>"
                )
                message["To"] = row["email"]
                message["Subject"] = titles[row["kind"]]
                message["Message-ID"] = "<" + row["id"] + "@print-studio.notifications>"
                message.set_content(
                    titles[row["kind"]]
                    + ".\n\nOrder reference: "
                    + row["public_id"]
                    + "\nView your order: "
                    + os.environ["SHOP_PUBLIC_ORIGIN"].rstrip("/")
                    + "/orders\n"
                )
                self.mail(message)
            else:
                self.push(
                    json.loads(row["subscription"]),
                    {
                        "title": "Print Studio",
                        "body": "You have a new website order update. Open your dashboard to review it.",
                        "tag": hashlib.sha256(row["alert_id"].encode()).hexdigest(),
                        "url": "/tracker.html",
                    },
                )
        except GoneSubscription:
            with self.db() as db:
                db.execute(
                    "DELETE FROM shop_push_subscriptions WHERE id=?",
                    (row["subscription_id"],),
                )
        except Exception:
            # Never persist provider exceptions: they can contain addresses/tokens/keys.
            self._finish(channel, row, claim, "DELIVERY_FAILED")
        else:
            self._finish(channel, row, claim)
        return True

    def run(self):
        while not self.stop.is_set():
            try:
                self.deliver_test()
                self.collect()
                for channel in ("email", "push"):
                    for _ in range(10):
                        if not self.deliver_one(channel):
                            break
            except Exception:
                pass  # A later poll retries; customer/order state is never rolled back.
            self.stop.wait(15)
