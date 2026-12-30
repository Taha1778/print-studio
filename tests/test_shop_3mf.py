import io
import pathlib
import sys
import tempfile
import unittest
import zipfile
import xml.etree.ElementTree as ET

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "studio"))
from shop_3mf import paint_facets, make_bambu_preview, CORE
from shop_worker import inspect_model, Rejected
from bambu_fixtures import project


class BambuColors(unittest.TestCase):
    def test_whole_face_slots_and_default(self):
        points = np.array([[0.0, 0, 0], [2, 0, 0], [0, 2, 0]])
        for code, slot in [
            ("", 2),
            ("0", 2),
            ("4", 1),
            ("8", 2),
            ("0C", 3),
            ("1C", 4),
            ("0FC", 18),
        ]:
            result = list(paint_facets(points, code, 2))
            self.assertEqual(len(result), 1)
            np.testing.assert_array_equal(result[0][0], points)
            self.assertEqual(result[0][1], slot)

    def test_subtriangle_positions_area_and_winding(self):
        points = np.array([[0.0, 0, 0], [2, 0, 0], [0, 2, 0]])
        # child 1 is encoded first; it occupies the side towards original vertex C.
        result = list(paint_facets(points, "481", 1))
        self.assertEqual([r[1] for r in result], [2, 1])
        np.testing.assert_array_equal(result[0][0], [[1, 1, 0], [0, 2, 0], [0, 0, 0]])
        for code, count in [("481", 2), ("4842", 3), ("480C1C3", 4), ("44811", 3)]:
            triangles = list(paint_facets(points, code, 1))
            self.assertEqual(len(triangles), count)
            areas = [np.cross(t[1] - t[0], t[2] - t[0])[2] / 2 for t, _ in triangles]
            self.assertTrue(all(a > 0 for a in areas))
            self.assertAlmostEqual(sum(areas), 2)

    def test_bad_paint_never_silently_drops_regions(self):
        for code in ["Q", "C", "1", "F", "44", "F" * 200]:
            with self.subTest(code=code), self.assertRaises(ValueError):
                list(paint_facets(np.eye(3), code, 1))

    def test_real_layout_external_parts_and_only_used_slots(self):
        with tempfile.TemporaryDirectory() as d:
            path = pathlib.Path(d) / "project.3mf"
            project(path)
            original = path.read_bytes()
            result = inspect_model(path, "3mf")
            self.assertEqual(result["boundsMm"], [45, 20, 20])
            self.assertEqual(result["triangles"], 24)
            self.assertEqual(
                [r["id"] for r in result["sourceRegions"]],
                ["bambu-slot-1", "bambu-slot-2"],
            )
            self.assertEqual(result["sourceColors"], ["#0a2989", "#c12e1f"])
            self.assertEqual(path.read_bytes(), original)
            preview = path.with_suffix(".preview.3mf")
            self.assertTrue(preview.exists())
            with zipfile.ZipFile(preview) as z:
                root = ET.fromstring(z.read("3D/3dmodel.model"))
            vertices = root.findall(f".//{{{CORE}}}vertex")
            self.assertEqual(min(float(v.get("x")) for v in vertices), -5)
            self.assertEqual(min(float(v.get("y")) for v in vertices), -2)
            self.assertEqual(min(float(v.get("z")) for v in vertices), 0)

    def test_identical_rgb_slots_remain_independently_mappable(self):
        with tempfile.TemporaryDirectory() as d:
            path = pathlib.Path(d) / "project.3mf"
            project(path, same_color=True)
            result = inspect_model(path, "3mf")
            self.assertEqual(len(result["sourceRegions"]), 2)
            self.assertEqual(len(result["sourceColors"]), 1)

    def test_painted_faces_and_subdivisions_survive_conversion(self):
        with tempfile.TemporaryDirectory() as d:
            path = pathlib.Path(d) / "project.3mf"
            project(path, painted=True)
            original = path.read_bytes()
            result = inspect_model(path, "3mf")
            self.assertEqual(result["triangles"], 18)
            self.assertEqual(result["boundsMm"], [20, 20, 20])
            self.assertEqual(len(result["sourceRegions"]), 4)
            self.assertEqual(path.read_bytes(), original)
            with zipfile.ZipFile(path.with_suffix(".preview.3mf")) as z:
                root = ET.fromstring(z.read("3D/3dmodel.model"))
            faces = root.findall(f".//{{{CORE}}}triangle")
            self.assertEqual({f.get("p1") for f in faces}, {"0", "1", "2", "3"})

    def test_invalid_paint_rejects_without_creating_misleading_preview(self):
        with tempfile.TemporaryDirectory() as d:
            path = pathlib.Path(d) / "project.3mf"
            project(path, painted=True, invalid_paint="C")
            with self.assertRaises(Rejected):
                inspect_model(path, "3mf")
            self.assertFalse(path.with_suffix(".preview.3mf").exists())

    def test_bambu_settings_do_not_override_standard_face_materials(self):
        import json

        with tempfile.TemporaryDirectory() as d:
            path = pathlib.Path(d) / "standard.3mf"
            project(path)
            with zipfile.ZipFile(path) as z:
                entries = {n: z.read(n) for n in z.namelist()}
            name = "3D/Objects/parts.model"
            root = ET.fromstring(entries[name])
            resources = root.find(f"{{{CORE}}}resources")
            group = ET.SubElement(resources, f"{{{CORE}}}basematerials", {"id": "99"})
            ET.SubElement(
                group, f"{{{CORE}}}base", {"name": "yellow", "displaycolor": "#FEC600"}
            )
            for o in resources.findall(f"{{{CORE}}}object"):
                o.set("pid", "99")
                o.set("pindex", "0")
            entries[name] = ET.tostring(root)
            with zipfile.ZipFile(path, "w") as z:
                for n, b in entries.items():
                    z.writestr(n, b)
            result = inspect_model(path, "3mf")
            self.assertIsNone(result["previewFormat"])
            self.assertEqual(result["sourceColors"], ["#fec600"])

    def test_missing_external_geometry_is_not_silently_omitted(self):
        with tempfile.TemporaryDirectory() as d:
            path = pathlib.Path(d) / "project.3mf"
            project(path)
            with zipfile.ZipFile(path) as z:
                entries = {n: z.read(n) for n in z.namelist() if "parts.model" not in n}
            with zipfile.ZipFile(path, "w") as z:
                for n, b in entries.items():
                    z.writestr(n, b)
            with self.assertRaises(Rejected):
                inspect_model(path, "3mf")

    def test_negative_parts_require_manual_check_instead_of_wrong_geometry(self):
        with tempfile.TemporaryDirectory() as d:
            path = pathlib.Path(d) / "project.3mf"
            project(path)
            with zipfile.ZipFile(path) as z:
                entries = {n: z.read(n) for n in z.namelist()}
            n = "Metadata/model_settings.config"
            entries[n] = entries[n].replace(b"normal_part", b"negative_part", 1)
            with zipfile.ZipFile(path, "w") as z:
                for name, b in entries.items():
                    z.writestr(name, b)
            with self.assertRaises(Rejected):
                inspect_model(path, "3mf")
