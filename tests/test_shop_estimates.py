import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import subprocess
import unittest
from unittest.mock import MagicMock, patch
import xml.etree.ElementTree as ET
import zipfile

sys.path[:0] = [
    str(Path(__file__).resolve().parents[1] / "studio"),
    str(Path(__file__).parent),
]
from shop_api import Store, encoded
from shop_slicer import estimate_local, prepare_project
from shop_worker import inspect_model
from bambu_fixtures import project
import test_shop


class EstimateLifecycleTests(unittest.TestCase):
    setUp = test_shop.ShopTests.setUp
    tearDown = test_shop.ShopTests.tearDown
    call = test_shop.ShopTests.call
    user = test_shop.ShopTests.user
    login = test_shop.ShopTests.login

    def ready_item(self):
        self.materials = json.loads(
            (
                Path(__file__).resolve().parents[1]
                / "docs/bambu-pla-basic-test-colors.json"
            ).read_text()
        )[:2]
        self.catalog = patch.dict(
            os.environ, {"SHOP_TEST_FILAMENT_CATALOG": json.dumps(self.materials)}
        )
        self.catalog.start()
        self.addCleanup(self.catalog.stop)
        d = self.call("drafts", "POST")
        d = self.call(
            "drafts/" + d["id"] + "/items",
            "POST",
            {"name": "cube.stl", "bytes": 10},
            revision=d["revision"],
        )
        i = d["items"][0]
        with self.store.db() as db:
            db.execute(
                "UPDATE shop_items SET state='ready',sha256=?,options=? WHERE id=?",
                ("a" * 64, encoded({"filaments": [self.materials[0]["id"]]}), i["id"]),
            )
        return d["id"], i["id"]

    def claim(self):
        return self.store.worker("POST", ["estimate-claim"], {})

    def finish(self, job, mg=12000):
        return self.store.worker(
            "POST",
            ["estimate-finish", job["item"]["id"]],
            {
                "fingerprint": job["fingerprint"],
                "state": "ready",
                "result": {
                    "totalMilligrams": mg,
                    "filamentUsage": [
                        {"filamentId": self.materials[0]["id"], "milligrams": mg}
                    ],
                    "preset": "Standard",
                },
            },
        )

    def test_estimate_includes_quantity_and_cannot_survive_configuration_change(self):
        d, i = self.ready_item()
        job = self.claim()
        self.assertIsNone(self.claim())  # exclusive live lease
        revision = self.call("drafts/" + d)["revision"]
        self.finish(job)
        draft = self.call("drafts/" + d)
        self.assertEqual(draft["revision"], revision)
        self.assertEqual(draft["items"][0]["estimate"]["totalMilligrams"], 12000)
        updated = self.call(
            f"drafts/{d}/items/{i}",
            "PATCH",
            {"quantity": 2},
            revision=draft["revision"],
        )
        self.assertEqual(updated["items"][0]["estimate"]["state"], "pending")
        newer = self.claim()
        self.assertNotEqual(newer["fingerprint"], job["fingerprint"])
        self.assertTrue(self.finish(job)["discarded"])
        self.finish(newer, 20000)
        self.assertEqual(
            self.call("drafts/" + d)["items"][0]["estimate"]["totalMilligrams"], 20000
        )

    def test_partial_colour_mapping_never_gets_sliced_and_delete_removes_estimate(self):
        d, i = self.ready_item()
        with self.store.db() as db:
            db.execute(
                "UPDATE shop_items SET analysis=? WHERE id=?",
                (encoded({"sourceRegions": [{"id": "a"}, {"id": "b"}]}), i),
            )
        self.assertIsNone(self.claim())
        with self.store.db() as db:
            db.execute("UPDATE shop_items SET analysis='{}' WHERE id=?", (i,))
        job = self.claim()
        draft = self.call("drafts/" + d)
        self.call(f"drafts/{d}/items/{i}", "DELETE", revision=draft["revision"])
        self.assertTrue(self.finish(job)["discarded"])
        with self.store.db() as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM shop_estimates").fetchone()[0], 0
            )

    def test_stock_colour_change_invalidates_estimate(self):
        d, i = self.ready_item()
        self.finish(self.claim())
        self.materials[0]["hex"] = "#010203"
        with patch.dict(
            os.environ, {"SHOP_TEST_FILAMENT_CATALOG": json.dumps(self.materials)}
        ):
            self.assertEqual(
                self.call("drafts/" + d)["items"][0]["estimate"]["state"], "pending"
            )


class LocalSlicingTests(unittest.TestCase):
    def setUp(self):
        import trimesh

        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "slicer"
        self.source = Path(self.temporary.name) / "cube.stl"
        self.original = trimesh.creation.box().export(file_type="stl")
        self.source.write_bytes(self.original)
        self.job = {
            "fingerprint": "a" * 64,
            "item": {
                "format": "stl",
                "sha256": hashlib.sha256(self.original).hexdigest(),
                "analysis": {},
                "options": {"filaments": ["pla"]},
                "quantity": 1,
            },
            "materials": [{"id": "pla", "hex": "#FF0000", "material": "PLA"}],
        }
        environment = patch.dict(
            os.environ,
            {"SHOP_SLICER_ROOT": str(self.root), "SHOP_SLICER_SSH_HOST": "server1"},
        )
        environment.start()
        self.addCleanup(environment.stop)

    def process(self, args, **kwargs):
        self.assertEqual(args[0], sys.executable)
        self.assertEqual(Path(args[1]).name, "shop_slice_runner.py")
        directory = Path(args[2])
        self.assertEqual(directory.parent, self.root / "jobs")
        self.assertEqual(directory.stat().st_mode & 0o777, 0o700)
        for name in ("input.3mf", "job.json"):
            self.assertEqual((directory / name).stat().st_mode & 0o777, 0o600)
        self.assertTrue(kwargs["start_new_session"])
        process = MagicMock()
        process.__enter__.return_value = process
        process.args = args
        process.pid = 12345
        process.returncode = 0
        process.communicate.return_value = (
            json.dumps({"state": "ready", "result": {"totalMilligrams": 80}}),
            "",
        )
        return process

    def test_local_job_ignores_ssh_setting_and_removes_private_working_copy(self):
        with patch("shop_slicer.subprocess.Popen", side_effect=self.process) as launch:
            self.assertEqual(
                estimate_local(self.source, self.job), {"totalMilligrams": 80}
            )
        launch.assert_called_once()
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assertEqual(list((self.root / "jobs").iterdir()), [])

    def test_digest_failure_cleans_job_without_launching_slicer(self):
        self.job["item"]["sha256"] = "0" * 64
        with patch("shop_slicer.subprocess.Popen") as launch:
            with self.assertRaisesRegex(ValueError, "digest changed"):
                estimate_local(self.source, self.job)
        launch.assert_not_called()
        self.assertEqual(list((self.root / "jobs").iterdir()), [])

    def test_timeout_kills_whole_job_and_removes_working_copy(self):
        import signal

        def timeout(args, **kwargs):
            process = self.process(args, **kwargs)
            process.communicate.side_effect = [
                subprocess.TimeoutExpired(args, 900),
                ("", ""),
            ]
            return process

        with patch("shop_slicer.subprocess.Popen", side_effect=timeout):
            with patch("shop_slicer.os.killpg") as kill:
                with self.assertRaises(subprocess.TimeoutExpired):
                    estimate_local(self.source, self.job)
        kill.assert_called_once_with(12345, signal.SIGKILL)
        self.assertEqual(list((self.root / "jobs").iterdir()), [])


class SlicingGeometryTests(unittest.TestCase):
    def test_profile_inheritance_keeps_cli_metadata_and_included_settings(self):
        path = Path(__file__).resolve().parents[1] / "scripts/shop_slice_runner.py"
        spec = importlib.util.spec_from_file_location("runner", path)
        runner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(runner)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "machine").mkdir()
            for name, data in {
                "base": {
                    "name": "base",
                    "from": "system",
                    "type": "machine",
                    "nozzle_diameter": ["0.4"],
                },
                "template": {"machine_start_gcode": "trusted profile"},
                "A1": {
                    "inherits": "base",
                    "include": ["template"],
                    "name": "A1",
                    "setting_id": "GM030",
                },
            }.items():
                (root / "machine" / (name + ".json")).write_text(json.dumps(data))
            with patch.object(runner, "PROFILES", root):
                result = runner.resolve("machine", "A1")
            self.assertEqual(result["name"], "A1")
            self.assertEqual(result["from"], "system")
            self.assertEqual(result["setting_id"], "GM030")
            self.assertEqual(result["nozzle_diameter"], ["0.4"])
            self.assertEqual(result["machine_start_gcode"], "trusted profile")
            self.assertNotIn("inherits", result)

    def test_standard_3mf_property_colours_are_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "input.3mf"
            fixture = (
                Path(__file__).resolve().parents[1] / "web/tests/make-color-fixture.py"
            )
            subprocess.run([sys.executable, str(fixture), str(source)], check=True)
            original = source.read_bytes()
            analysis = inspect_model(source, "3mf")
            materials = [
                {"id": "red", "hex": "#ff0000", "material": "PLA"},
                {"id": "blue", "hex": "#0000ff", "material": "PLA"},
            ]
            item = {
                "format": "3mf",
                "sha256": hashlib.sha256(original).hexdigest(),
                "analysis": analysis,
                "options": {
                    "filaments": ["red", "blue"],
                    "colorMap": {"#ff0000": "red", "#0000ff": "blue"},
                },
                "quantity": 1,
            }
            target = Path(directory) / "generated.3mf"
            prepare_project(source, item, materials, target)
            with zipfile.ZipFile(target) as z:
                root = ET.fromstring(z.read("3D/3dmodel.model"))
            tags = root.findall(
                ".//{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}triangle"
            )
            self.assertEqual(
                [t.get("paint_color") for t in tags], ["4"] * 6 + ["8"] * 6
            )
            self.assertEqual(source.read_bytes(), original)

    def test_four_region_project_preserves_paint_and_original(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "input.3mf"
            project(source, painted=True, same_color=True)
            original = source.read_bytes()
            analysis = inspect_model(source, "3mf")
            materials = json.loads(
                (
                    Path(__file__).resolve().parents[1]
                    / "docs/bambu-pla-basic-test-colors.json"
                ).read_text()
            )[:4]
            options = {
                "filaments": [m["id"] for m in materials],
                "colorMap": {
                    r["id"]: m["id"]
                    for r, m in zip(analysis["sourceRegions"], materials)
                },
            }
            item = {
                "format": "3mf",
                "sha256": hashlib.sha256(original).hexdigest(),
                "analysis": analysis,
                "options": options,
                "quantity": 2,
            }
            target = Path(directory) / "generated.3mf"
            prepare_project(source, item, materials, target)
            with zipfile.ZipFile(target) as z:
                root = ET.fromstring(z.read("3D/3dmodel.model"))
            ns = {"c": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}
            from shop_3mf import paint_facets
            import numpy as np

            points = np.asarray(
                [
                    [float(v.get(k)) for k in ("x", "y", "z")]
                    for v in root.findall(".//c:vertex", ns)
                ]
            )
            decoded = []
            for t in root.findall(".//c:triangle", ns):
                indices = [int(t.get(k)) for k in ("v1", "v2", "v3")]
                decoded.extend(paint_facets(points[indices], t.get("paint_color"), 1))
            self.assertEqual({slot for _, slot in decoded}, {1, 2, 3, 4})
            self.assertEqual(len(root.findall(".//c:build/c:item", ns)), 2)
            self.assertEqual(len(root.findall(".//c:triangle", ns)), 12)
            self.assertEqual(len(decoded), analysis["triangles"])
            self.assertEqual(source.read_bytes(), original)

    def test_slicer_totals_sum_all_plates_and_colours(self):
        path = Path(__file__).resolve().parents[1] / "scripts/shop_slice_runner.py"
        spec = importlib.util.spec_from_file_location("runner", path)
        runner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(runner)
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "output.3mf"
            with zipfile.ZipFile(output, "w") as z:
                z.writestr(
                    "Metadata/slice_info.config",
                    '<config><plate><filament id="1" used_g="11.25"/><filament id="2" used_g="4.5"/></plate><plate><filament id="1" used_g="2.25"/></plate></config>',
                )
            self.assertEqual(
                runner.parse_usage(output, [{"id": "red"}, {"id": "blue"}]),
                [
                    {"filamentId": "red", "milligrams": 13500},
                    {"filamentId": "blue", "milligrams": 4500},
                ],
            )
