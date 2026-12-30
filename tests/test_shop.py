import datetime as dt, json, os, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "studio"))
from shop_api import Store, Problem, digest


class ShopTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.sent = []
        self.store = Store(
            Path(self.tmp.name) / "shop.sqlite3", lambda *args: self.sent.append(args)
        )
        self.user("one@example.test")
        self.a = self.login("one@example.test")

    def test_official_test_palette_is_separate_and_cannot_checkout(self):
        palette = json.loads(
            (
                Path(__file__).resolve().parents[1]
                / "docs/bambu-pla-basic-test-colors.json"
            ).read_text()
        )
        with patch.dict(
            os.environ, {"SHOP_TEST_FILAMENT_CATALOG": json.dumps(palette)}
        ):
            colors = self.store.materials()
            self.assertEqual(len(colors), 30)
            self.assertTrue(all(c["testOnly"] for c in colors))
            self.assertEqual(
                next(c["hex"] for c in colors if c["color"] == "Red"), "#C12E1F"
            )
            for action in (self.store.quote, self.store.place_order):
                with self.assertRaises(Problem) as error:
                    action(self.a, {})
                self.assertEqual(error.exception.code, "TEST_COLORS")

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, path, method="GET", body=None, session=None, revision=None):
        return self.store.dispatch(
            method, path, body or {}, session or self.a, revision, client="test"
        )

    def user(self, email):
        self.store.dispatch(
            "POST",
            "auth/register",
            {"email": email, "name": "Test Person", "password": "correct-password-123"},
            client="test",
        )
        token = self.sent[-1][2]
        self.store.dispatch("POST", "auth/verify", {"token": token}, client="test")

    def login(self, email):
        return self.store.dispatch(
            "POST",
            "auth/login",
            {"email": email, "password": "correct-password-123"},
            client="test",
        )["token"]

    def test_registration_retry_resends_without_replacing_pending_account(self):
        body = {
            "email": "pending@example.test",
            "name": "Original Person",
            "password": "original-password-123",
        }
        self.store.dispatch("POST", "auth/register", body, client="test")
        old_token = self.sent[-1][2]
        with self.store.db() as db:
            before = dict(
                db.execute(
                    "SELECT * FROM shop_accounts WHERE email=?", (body["email"],)
                ).fetchone()
            )
        self.store.dispatch(
            "POST",
            "auth/register",
            {**body, "name": "Replacement", "password": "replacement-password-123"},
            client="test",
        )
        fresh_token = self.sent[-1][2]
        self.assertNotEqual(old_token, fresh_token)
        with self.store.db() as db:
            after = dict(
                db.execute(
                    "SELECT * FROM shop_accounts WHERE email=?", (body["email"],)
                ).fetchone()
            )
            self.assertEqual(before, after)
        with self.assertRaises(Problem):
            self.store.dispatch(
                "POST", "auth/verify", {"token": old_token}, client="test"
            )
        self.store.dispatch(
            "POST", "auth/verify", {"token": fresh_token}, client="test"
        )
        self.assertTrue(
            self.store.dispatch(
                "POST",
                "auth/login",
                {"email": body["email"], "password": body["password"]},
                client="test",
            )["token"]
        )

    def test_registration_retry_keeps_google_and_verified_methods(self):
        count = len(self.sent)
        body = {
            "email": "one@example.test",
            "name": "Retry",
            "password": "replacement-password-123",
        }
        self.store.dispatch("POST", "auth/register", body, client="test")
        self.assertEqual(len(self.sent), count)
        with self.store.db() as db:
            db.execute(
                "UPDATE shop_accounts SET method='google',password_hash=NULL,google_sub='fixture-google-id' WHERE email=?",
                (body["email"],),
            )
        self.store.dispatch("POST", "auth/register", body, client="test")
        self.assertEqual(len(self.sent), count)
        with self.store.db() as db:
            row = db.execute(
                "SELECT method,password_hash FROM shop_accounts WHERE email=?",
                (body["email"],),
            ).fetchone()
            self.assertEqual(tuple(row), ("google", None))

    def test_login_gate_token_replay_and_reset_revocation(self):
        with self.assertRaises(Problem):
            self.store.account("invalid")
        token = self.sent[-1][2]
        with self.assertRaises(Problem):
            self.store.dispatch("POST", "auth/verify", {"token": token}, client="test")
        self.call("auth/reset-request", "POST", {"email": "one@example.test"})
        reset = self.sent[-1][2]
        self.call(
            "auth/reset", "POST", {"token": reset, "password": "another-password-123"}
        )
        with self.assertRaises(Problem):
            self.store.account(self.a)

    def test_cross_account_denial(self):
        d = self.call("drafts", "POST")
        self.user("two@example.test")
        b = self.login("two@example.test")
        with self.assertRaises(Problem) as e:
            self.call("drafts/" + d["id"], session=b)
        self.assertEqual(e.exception.status, 404)

    def test_draft_revision_limits_and_approval_gate(self):
        d = self.call("drafts", "POST")
        created = d["created"]
        d = self.call(
            "drafts/" + d["id"] + "/items",
            "POST",
            {"name": "test.stl", "bytes": 10},
            revision=d["revision"],
        )
        with self.assertRaises(Problem):
            self.call(
                "drafts/" + d["id"] + "/items",
                "POST",
                {"name": "test.stl", "bytes": 10},
                revision=1,
            )
        i = d["items"][0]
        with self.assertRaises(Problem):
            self.call(
                f"drafts/{d['id']}/items/{i['id']}",
                "PATCH",
                {"quantity": 6},
                revision=d["revision"],
            )
        with self.assertRaises(Problem):
            self.call(
                f"drafts/{d['id']}/items/{i['id']}/approval",
                "POST",
                {"configHash": "bad"},
                revision=d["revision"],
            )
        self.assertEqual(d["expires"], created + 90 * 86400)

    def test_file_boundary_and_no_fake_price(self):
        d = self.call("drafts", "POST")
        for body in [
            {"name": "no.exe", "bytes": 5},
            {"name": "too.stl", "bytes": 100_000_001},
        ]:
            with self.assertRaises(Problem):
                self.call(
                    "drafts/" + d["id"] + "/items", "POST", body, revision=d["revision"]
                )
        with self.assertRaises(Problem) as e:
            self.call("quotes", "POST", {"draftId": d["id"]})
        self.assertEqual(e.exception.code, "APPROVAL_REQUIRED")

    def test_completed_upload_is_idempotently_refused(self):
        d = self.call("drafts", "POST")
        d = self.call(
            "drafts/" + d["id"] + "/items",
            "POST",
            {"name": "test.stl", "bytes": 10},
            revision=d["revision"],
        )
        i = d["items"][0]
        path = f"drafts/{d['id']}/items/{i['id']}/uploaded"
        self.call(path, "POST", {"bytes": 10, "sha256": "a" * 64})
        with self.assertRaises(Problem):
            self.call(path, "POST", {"bytes": 10, "sha256": "a" * 64})
        with self.store.db() as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM shop_jobs").fetchone()[0], 1
            )

    def test_address_owner_scope_and_no_labels(self):
        address = {
            "fullName": "Test Person",
            "phone": "01012345678",
            "governorate": "Cairo",
            "city": "Nasr City",
            "street": "Test Street",
            "building": "10",
            "label": "ignore",
        }
        result = self.call("addresses", "POST", address)
        self.assertNotIn("label", result["data"])
        self.user("two@example.test")
        b = self.login("two@example.test")
        self.call("addresses/" + result["id"], "DELETE", session=b)
        self.assertEqual(len(self.call("addresses")), 1)

    def test_unverified_password_cannot_enter_shop(self):
        self.store.dispatch(
            "POST",
            "auth/register",
            {
                "email": "three@example.test",
                "name": "Test",
                "password": "correct-password-123",
            },
            client="test",
        )
        with self.assertRaises(Problem) as e:
            self.login("three@example.test")
        self.assertEqual(e.exception.status, 403)

    def test_bambu_slots_require_complete_mapping_even_with_identical_rgb(self):
        palette = json.loads(
            (
                Path(__file__).resolve().parents[1]
                / "docs/bambu-pla-basic-test-colors.json"
            ).read_text()
        )[:2]
        d = self.call("drafts", "POST")
        d = self.call(
            f"drafts/{d['id']}/items",
            "POST",
            {"name": "parts.3mf", "bytes": 10},
            revision=d["revision"],
        )
        item = d["items"][0]
        analysis = {
            "sourceColors": ["#ffffff"],
            "sourceRegions": [
                {"id": "bambu-slot-1", "color": "#ffffff"},
                {"id": "bambu-slot-2", "color": "#ffffff"},
            ],
        }
        with self.store.db() as db:
            db.execute(
                "UPDATE shop_items SET state='ready',sha256=?,analysis=? WHERE id=?",
                ("a" * 64, json.dumps(analysis), item["id"]),
            )
        path = f"drafts/{d['id']}/items/{item['id']}"
        with patch.dict(
            os.environ,
            {
                "SHOP_TEST_FILAMENT_CATALOG": json.dumps(palette),
                "SHOP_PRINT_PRESETS": '[{"id":"standard"}]',
            },
        ):
            options = {
                "colorMap": {"bambu-slot-1": palette[0]["id"]},
            }
            d = self.call(path, "PATCH", {"options": options}, revision=d["revision"])
            with self.assertRaises(Problem) as missing:
                self.call(path + "/approval", "POST", {"configHash": "none"})
            self.assertEqual(missing.exception.code, "COLORS")
            options["colorMap"]["bambu-slot-2"] = palette[1]["id"]
            d = self.call(path, "PATCH", {"options": options}, revision=d["revision"])
            from shop_api import encoded

            config = digest(
                encoded(
                    {
                        "sha": "a" * 64,
                        "options": d["items"][0]["options"],
                        "unit": "declared",
                    }
                )
            )
            d = self.call(
                path + "/approval",
                "POST",
                {"configHash": config},
                revision=d["revision"],
            )
            self.assertIsNotNone(d["items"][0]["approval"])

    def test_ten_file_limit(self):
        d = self.call("drafts", "POST")
        for i in range(10):
            d = self.call(
                "drafts/" + d["id"] + "/items",
                "POST",
                {"name": str(i) + ".stl", "bytes": 10},
                revision=d["revision"],
            )
        with self.assertRaises(Problem):
            self.call(
                "drafts/" + d["id"] + "/items",
                "POST",
                {"name": "11.stl", "bytes": 10},
                revision=d["revision"],
            )

    def test_exhausted_processing_job_does_not_stay_processing(self):
        d = self.call("drafts", "POST")
        d = self.call(
            "drafts/" + d["id"] + "/items",
            "POST",
            {"name": "retry.stl", "bytes": 10},
            revision=d["revision"],
        )
        item = d["items"][0]
        self.call(
            f"drafts/{d['id']}/items/{item['id']}/uploaded",
            "POST",
            {"bytes": 10, "sha256": "a" * 64},
        )
        for _ in range(3):
            job = self.store.worker("POST", ["claim"], {})
            self.assertIsNotNone(job)
            with self.store.db() as db:
                db.execute("UPDATE shop_jobs SET lease=0 WHERE id=?", (job["id"],))
        self.assertIsNone(self.store.worker("POST", ["claim"], {}))
        final = self.call("drafts/" + d["id"])
        self.assertEqual(final["items"][0]["state"], "failed")
        self.assertIn("contact", final["items"][0]["error"])


class CheckoutTests(unittest.TestCase):
    call = ShopTests.call
    user = ShopTests.user
    login = ShopTests.login
    tearDown = ShopTests.tearDown

    def setUp(self):
        ShopTests.setUp(self)
        with self.store.db() as db:
            db.executescript("""
CREATE TABLE customers(id INTEGER PRIMARY KEY AUTOINCREMENT,identity_key TEXT UNIQUE,name TEXT,created REAL);
CREATE TABLE orders(id INTEGER PRIMARY KEY AUTOINCREMENT,customer_id INTEGER,description TEXT,status TEXT,created REAL,confirmation TEXT);
CREATE TABLE order_events(id INTEGER PRIMARY KEY,order_id INTEGER,status TEXT,at REAL);
CREATE TABLE order_references(kind TEXT,reference TEXT,order_id INTEGER);
CREATE TABLE customer_accounts(platform TEXT,account_id TEXT,customer_id INTEGER);
""")
        self.env = patch.dict(
            os.environ,
            {
                "SHOP_COD_ENABLED": "true",
                "SHOP_PRICING_URL": "https://pricing.test/quote",
                "SHOP_FILAMENT_CATALOG": json.dumps(
                    [{"id": "blue", "sku": "BLUE", "bufferGrams": 10}]
                ),
            },
        )
        self.env.start()
        self.addCleanup(self.env.stop)
        self.materials = patch.object(
            self.store, "materials", return_value=[{"id": "blue", "sku": "BLUE"}]
        )
        self.materials.start()
        self.addCleanup(self.materials.stop)
        self.levels = patch.object(
            self.store, "stock_levels", return_value={"BLUE": 100}
        )
        self.levels.start()
        self.addCleanup(self.levels.stop)
        self.address = self.call(
            "addresses",
            "POST",
            {
                "fullName": "Test",
                "phone": "01012345678",
                "governorate": "Cairo",
                "city": "Cairo",
                "street": "Test",
                "building": "1",
            },
        )

    def quote_fixture(self):
        d = self.call("drafts", "POST")
        d = self.call(
            "drafts/" + d["id"] + "/items",
            "POST",
            {"name": "test.stl", "bytes": 100},
            revision=d["revision"],
        )
        item = d["items"][0]
        with self.store.db() as db:
            db.execute(
                "UPDATE shop_items SET state='ready',sha256=?,options=?,approval=? WHERE id=?",
                (
                    "a" * 64,
                    json.dumps({"filaments": ["blue"], "preset": "test"}),
                    json.dumps({"approved": True}),
                    item["id"],
                ),
            )
        q = {
            "currency": "EGP",
            "eligible": True,
            "items": [
                {
                    "id": item["id"],
                    "amountPiastres": 10000,
                    "filamentUsage": [{"filamentId": "blue", "milligrams": 60000}],
                }
            ],
            "deliveryPiastres": 500,
            "discountPiastres": 0,
            "totalPiastres": 10500,
        }
        from unittest.mock import MagicMock

        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(q).encode()
        with patch("shop_api.urllib.request.urlopen", return_value=response):
            return self.call(
                "quotes", "POST", {"draftId": d["id"], "addressId": self.address["id"]}
            )

    def test_checkout_still_requires_print_settings_after_color_approval(self):
        q = self.quote_fixture()
        with self.store.db() as db:
            draft_id = db.execute(
                "SELECT draft_id FROM shop_quotes WHERE id=?", (q["id"],)
            ).fetchone()[0]
            db.execute(
                "UPDATE shop_items SET options=? WHERE draft_id=?",
                (json.dumps({"filaments": ["blue"]}), draft_id),
            )
        with self.assertRaises(Problem) as missing:
            self.call(
                "quotes", "POST", {"draftId": draft_id, "addressId": self.address["id"]}
            )
        self.assertEqual(missing.exception.code, "PRINT_OPTIONS_REQUIRED")

    def test_confirmation_is_atomic_and_idempotent(self):
        q = self.quote_fixture()
        body = {
            "quoteId": q["id"],
            "addressId": self.address["id"],
            "idempotencyKey": "checkout-key-123456789",
        }
        first = self.call("orders", "POST", body)
        self.assertEqual(first, self.call("orders", "POST", body))
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM orders").fetchone()[0], 1)
            self.assertEqual(
                db.execute("SELECT count(*) FROM shop_reservations").fetchone()[0], 1
            )
        with self.assertRaises(Problem) as e:
            self.call("orders", "POST", {**body, "addressId": "different"})
        self.assertEqual(e.exception.code, "IDEMPOTENCY_MISMATCH")

    def test_two_last_stock_orders_cannot_both_confirm(self):
        from concurrent.futures import ThreadPoolExecutor

        a, b = self.quote_fixture(), self.quote_fixture()

        def confirm(q):
            try:
                return self.call(
                    "orders",
                    "POST",
                    {
                        "quoteId": q["id"],
                        "addressId": self.address["id"],
                        "idempotencyKey": "key-" + q["id"],
                    },
                )
            except Problem as e:
                return e.code

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(confirm, [a, b]))
        self.assertEqual(sum(isinstance(r, dict) for r in results), 1)
        self.assertIn("STOCK_CHANGED", results)

    def test_empty_account_deletion_revokes_sessions_and_finishes(self):
        result = self.call("account/delete", "POST", {})
        self.assertIn("started", result["message"])
        with self.assertRaises(Problem):
            self.store.account(self.a)
        jobs = self.store.worker("GET", ["deletions"], {})
        self.store.worker("POST", ["deleted", jobs[0]["id"]], {})
        with self.store.db() as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM shop_accounts").fetchone()[0], 0
            )


class ModelTests(unittest.TestCase):
    def test_millimetres_and_review_without_repairs(self):
        import trimesh
        from shop_worker import inspect_model, Rejected

        with tempfile.TemporaryDirectory() as d:
            file = Path(d) / "model.stl"
            mesh = trimesh.creation.box(extents=(5, 3, 1))
            file.write_bytes(mesh.export(file_type="stl"))
            result = inspect_model(file, "stl")
            self.assertEqual(result["boundsMm"], [5, 3, 1])
            self.assertEqual(result["sourceUnit"], "millimeter")
            mesh.update_faces(list(range(len(mesh.faces) - 1)))
            file.write_bytes(mesh.export(file_type="stl"))
            original = file.read_bytes()
            result = inspect_model(file, "stl")
            self.assertEqual(result["printability"], "needs_review")
            self.assertIn("topology", result["reviewReasons"])
            self.assertEqual(file.read_bytes(), original)

    def test_fit_requires_review_and_unreadable_file_is_rejected(self):
        import trimesh
        from shop_worker import inspect_model, Rejected

        with tempfile.TemporaryDirectory() as d:
            file = Path(d) / "model.stl"
            file.write_bytes(
                trimesh.creation.box(extents=(300, 10, 10)).export(file_type="stl")
            )
            result = inspect_model(file, "stl")
            self.assertIn("printer_fit", result["reviewReasons"])
            file.write_bytes(b"not a model")
            with self.assertRaises(Rejected):
                inspect_model(file, "stl")


if __name__ == "__main__":
    unittest.main()


class ThreeMFTests(unittest.TestCase):
    def test_declared_units_and_flat_color_are_preserved(self):
        import zipfile, trimesh
        from shop_worker import inspect_model

        mesh = trimesh.creation.box(extents=[5, 3, 1])
        vertices = "".join(
            f'<vertex x="{v[0]}" y="{v[1]}" z="{v[2]}"/>' for v in mesh.vertices
        )
        triangles = "".join(
            f'<triangle v1="{v[0]}" v2="{v[1]}" v3="{v[2]}"/>' for v in mesh.faces
        )
        for unit, factor in [("millimeter", 1), ("centimeter", 10), ("inch", 25.4)]:
            with self.subTest(unit=unit), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "model.3mf"
                xml = f'<model xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" unit="{unit}"><resources><basematerials id="2"><base name="red" displaycolor="#FF0000"/></basematerials><object id="1" pid="2" pindex="0" type="model"><mesh><vertices>{vertices}</vertices><triangles>{triangles}</triangles></mesh></object></resources><build><item objectid="1"/></build></model>'
                with zipfile.ZipFile(path, "w") as archive:
                    archive.writestr("3D/3dmodel.model", xml)
                result = inspect_model(path, "3mf")
                self.assertEqual(
                    result["boundsMm"],
                    [round(5 * factor, 5), round(3 * factor, 5), round(factor, 5)],
                )
                self.assertEqual(result["sourceColors"], ["#ff0000"])

    def test_production_extension_external_objects_and_transforms(self):
        import zipfile, trimesh
        from shop_worker import inspect_model

        mesh = trimesh.creation.box(extents=[5, 3, 1])
        vertices = "".join(
            f'<vertex x="{v[0]}" y="{v[1]}" z="{v[2]}"/>' for v in mesh.vertices
        )
        triangles = "".join(
            f'<triangle v1="{v[0]}" v2="{v[1]}" v3="{v[2]}"/>' for v in mesh.faces
        )
        head = '<model xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" requiredextensions="p" unit="millimeter">'
        child = (
            head
            + f'<resources><object id="1" type="model"><mesh><vertices>{vertices}</vertices><triangles>{triangles}</triangles></mesh></object></resources><build/></model>'
        )
        root = (
            head
            + '<resources><object id="2" type="model"><components><component objectid="1" p:path="/3D/Objects/part.model"/></components></object></resources><build><item objectid="2"/><item objectid="2" transform="1 0 0 0 1 0 0 0 1 10 0 0"/></build></model>'
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "project.3mf"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("3D/3dmodel.model", root)
                archive.writestr("3D/Objects/part.model", child)
                archive.writestr(
                    "Metadata/project_settings.config",
                    '{"printer_model":"Bambu Lab A1 mini"}',
                )
            original = path.read_bytes()
            result = inspect_model(path, "3mf")
            self.assertEqual(result["boundsMm"], [15, 3, 1])
            self.assertEqual(path.read_bytes(), original)

    def test_unknown_required_extension_is_rejected(self):
        import zipfile
        from shop_worker import inspect_model, Rejected

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "model.3mf"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr(
                    "3D/3dmodel.model",
                    '<model xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" xmlns:m="https://unknown.test/material" requiredextensions="m"/>',
                )
            with self.assertRaises(Rejected):
                inspect_model(path, "3mf")


class NotificationTests(unittest.TestCase):
    call = ShopTests.call
    user = ShopTests.user
    login = ShopTests.login
    tearDown = ShopTests.tearDown
    quote_fixture = CheckoutTests.quote_fixture

    def setUp(self):
        CheckoutTests.setUp(self)
        from shop_notifications import Notifications
        import time

        self.stamp = int(time.time())
        self.messages = []
        self.pushes = []
        self.notifications = Notifications(
            self.store.path,
            mail=self.messages.append,
            push=lambda *v: self.pushes.append(v),
            clock=lambda: self.stamp,
        )
        self.origin = patch.dict(
            os.environ, {"SHOP_PUBLIC_ORIGIN": "https://print.test"}
        )
        self.origin.start()
        self.addCleanup(self.origin.stop)
        quote = self.quote_fixture()
        self.order = self.call(
            "orders",
            "POST",
            {
                "quoteId": quote["id"],
                "addressId": self.address["id"],
                "idempotencyKey": "notification-fixture-key",
            },
        )["id"]

    def subscription(self):
        import base64

        encode = lambda v: base64.urlsafe_b64encode(v).decode().rstrip("=")
        return {
            "endpoint": "https://fcm.googleapis.com/fcm/send/test-only",
            "keys": {"p256dh": encode(b"\x04" + b"a" * 64), "auth": encode(b"b" * 16)},
        }

    def test_only_milestones_once_and_owner_inbox(self):
        with self.store.db() as db:
            order = db.execute(
                "SELECT order_id FROM shop_order_links WHERE public_id=?", (self.order,)
            ).fetchone()[0]
            for state in (
                "preparing",
                "printing",
                "ready",
                "ready",
                "out_for_shipment",
                "delivered",
            ):
                db.execute(
                    "INSERT INTO order_events(order_id,status,at) VALUES(?,?,?)",
                    (order, state, self.stamp),
                )
        self.notifications.collect()
        self.notifications.collect()
        while self.notifications.deliver_one("email"):
            pass
        self.assertEqual(len(self.messages), 3)
        self.assertEqual(
            {str(m["Subject"]) for m in self.messages},
            {
                "Your order is confirmed",
                "Your print is ready",
                "Your order is out for shipment",
            },
        )
        self.assertTrue(all("/orders" in m.get_content() for m in self.messages))
        self.assertEqual(self.notifications.inbox()["unread"], 1)
        self.call("orders/" + self.order + "/cancel", "POST")
        self.notifications.collect()
        self.notifications.collect()
        self.assertEqual(self.notifications.inbox()["unread"], 2)

    def test_retry_has_backoff_and_same_message_id(self):
        attempts = []

        def fail(message):
            attempts.append(message["Message-ID"])
            raise OSError("secret must not persist")

        self.notifications.mail = fail
        self.assertTrue(self.notifications.deliver_one("email"))
        self.assertFalse(self.notifications.deliver_one("email"))
        self.stamp += 61
        self.notifications.mail = lambda message: attempts.append(message["Message-ID"])
        self.assertTrue(self.notifications.deliver_one("email"))
        self.assertEqual(attempts[0], attempts[1])
        with self.store.db() as db:
            row = db.execute(
                "SELECT state,attempts,last_error FROM shop_order_notifications"
            ).fetchone()
            self.assertEqual(tuple(row), ("sent", 2, None))

    def test_parallel_delivery_has_one_lease(self):
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(
                pool.map(lambda _: self.notifications.deliver_one("email"), range(2))
            )
        self.assertEqual(results.count(True), 1)
        self.assertEqual(len(self.messages), 1)

    def test_unconfigured_smtp_does_not_consume_retries(self):
        from shop_notifications import deliver_smtp

        self.notifications.mail = deliver_smtp
        with patch.dict(os.environ, {"SHOP_SMTP_HOST": ""}):
            self.assertFalse(self.notifications.deliver_one("email"))
        with self.store.db() as db:
            self.assertEqual(
                db.execute("SELECT attempts FROM shop_order_notifications").fetchone()[
                    0
                ],
                0,
            )

    def test_subscription_requires_owner_gate_and_public_push_host(self):
        action = {"action": "subscribe", "subscription": self.subscription()}
        with self.assertRaises(ValueError):
            self.notifications.owner_action(action)
        self.notifications.update_device(action, orders=True)
        self.notifications.collect()
        self.assertTrue(self.notifications.deliver_one("push"))
        self.assertEqual(len(self.pushes), 1)
        payload = self.pushes[0][1]
        self.assertNotIn(self.order, json.dumps(payload))
        self.assertNotIn("one@example.test", json.dumps(payload))
        for endpoint in (
            "http://127.0.0.1/private",
            "https://fcm.googleapis.com.evil.test/",
            "https://fcm.googleapis.com:8765/private",
        ):
            with self.assertRaises(ValueError):
                self.notifications.update_device(
                    {
                        "action": "subscribe",
                        "subscription": {**self.subscription(), "endpoint": endpoint},
                    },
                    orders=True,
                )

    def test_gone_subscription_and_read_alert(self):
        from shop_notifications import GoneSubscription

        self.notifications.update_device(
            {"action": "subscribe", "subscription": self.subscription()},
            orders=True,
        )
        self.notifications.collect()

        def gone(*args):
            raise GoneSubscription()

        self.notifications.push = gone
        self.notifications.deliver_one("push")
        with self.store.db() as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM shop_push_subscriptions").fetchone()[
                    0
                ],
                0,
            )
            self.assertEqual(
                db.execute("SELECT count(*) FROM shop_push_deliveries").fetchone()[0], 0
            )
        alerts = self.notifications.inbox()["alerts"]
        self.notifications.owner_action(
            {"action": "seen", "ids": [a["id"] for a in alerts]}
        )
        self.assertEqual(self.notifications.inbox()["unread"], 0)

    def test_deleting_account_suppresses_email_and_erases_alerts(self):
        self.notifications.collect()
        with self.store.db() as db:
            account = db.execute("SELECT id FROM shop_accounts").fetchone()[0]
            db.execute(
                "UPDATE shop_accounts SET state='deleting' WHERE id=?", (account,)
            )
        self.assertFalse(self.notifications.deliver_one("email"))
        with self.store.db() as db:
            self.store.erase_account(db, account)
            self.assertEqual(
                db.execute("SELECT count(*) FROM shop_owner_alerts").fetchone()[0], 0
            )
            self.assertEqual(
                db.execute("SELECT count(*) FROM shop_order_notifications").fetchone()[
                    0
                ],
                0,
            )
