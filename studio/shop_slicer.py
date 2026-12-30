"""Private, bounded Bambu A1 estimate jobs. Never returns volume-based guesses."""

import hashlib
import io
import json
import os
import posixpath
from pathlib import Path
import re
import secrets
import shutil
import signal
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile

CORE = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
PRESETS = {
    "standard": ("Standard", "0.20mm Standard @BBL A1"),
    "fine": ("Fine Detail", "0.12mm Fine @BBL A1"),
    "strong": ("Strong", "0.20mm Strength @BBL A1"),
}


def remap_paint(encoded, default, slots):
    """Remap native paint leaves without subdividing or repairing the source mesh."""
    source = [int(c, 16) for c in reversed(encoded)] if encoded else [0]
    cursor, output = 0, []

    def take():
        nonlocal cursor
        if cursor >= len(source):
            raise ValueError("Incomplete paint tree")
        value = source[cursor]
        cursor += 1
        return value

    def visit(depth=0):
        if depth > 100:
            raise ValueError("Excessive paint depth")
        code = take()
        splits, side = code & 3, code >> 2
        if splits:
            if side > 2 or (splits == 3 and side):
                raise ValueError("Invalid paint subdivision")
            output.append(code)
            for _ in range(splits + 1):
                visit(depth + 1)
        else:
            state = side
            if state == 3:
                while True:
                    extra = take()
                    state += extra
                    if extra != 15:
                        break
            selected = slots[state or default]
            output.extend([selected << 2] if selected < 3 else [12, selected - 3])

    visit()
    if cursor != len(source):
        raise ValueError("Trailing paint data")
    return "".join(format(v, "X") for v in reversed(output))


def read_3mf(path, mapping, native_slots=None):
    """Read standard property tables and the complete build graph without visual-library colour loss."""
    import numpy as np

    factors = {
        "micron": 0.001,
        "millimeter": 1,
        "centimeter": 10,
        "meter": 1000,
        "inch": 25.4,
        "foot": 304.8,
    }
    with zipfile.ZipFile(path) as z:
        models = {
            n: ET.fromstring(z.read(n))
            for n in z.namelist()
            if n.lower().endswith(".model")
        }
        defaults, parts = {}, {}
        settings = next(
            (n for n in z.namelist() if n.lower() == "metadata/model_settings.config"),
            None,
        )
        if native_slots and settings:

            def extruder(node, fallback):
                meta = {m.get("key"): m.get("value") for m in node.findall("metadata")}
                return int(meta.get("extruder", "0")) or fallback

            for obj in ET.fromstring(z.read(settings)).findall("object"):
                defaults[obj.get("id")] = extruder(obj, 1)
                for part in obj.findall("part"):
                    parts[obj.get("id"), part.get("id")] = extruder(
                        part, defaults[obj.get("id")]
                    )
    if len({r.get("unit", "millimeter") for r in models.values()}) != 1:
        raise ValueError("Mixed model units need review")
    main = next(n for n in models if n.lower() == "3d/3dmodel.model")
    factor = factors[models[main].get("unit", "millimeter")]
    tables, objects = {}, {}
    for name, root in models.items():
        for e in root.find(f"{{{CORE}}}resources"):
            if e.tag.rsplit("}", 1)[-1] == "object":
                objects[name, e.get("id")] = e
            elif e.tag.rsplit("}", 1)[-1] in ("basematerials", "colorgroup"):
                tables[name, e.get("id")] = [
                    (
                        b.get("name"),
                        (b.get("displaycolor") or b.get("color") or "")[:7].lower(),
                    )
                    for b in e
                ]
    visited = 0

    def transform(text):
        out = np.eye(4)
        if text:
            values = np.asarray([float(v) for v in text.split()])
            if len(values) != 12 or not np.isfinite(values).all():
                raise ValueError("Invalid transform")
            out[:, :3] = values.reshape(4, 3)
        return out

    def walk(name, oid, matrix, ancestors, inherited=1, parent=None):
        nonlocal visited
        visited += 1
        key = name, oid
        if key in ancestors or len(ancestors) > 100 or visited > 100_000:
            raise ValueError("Invalid component graph")
        obj = objects[key]
        default = parts.get(
            (parent, oid), defaults.get(oid, inherited) if name == main else inherited
        )
        mesh = obj.find(f"{{{CORE}}}mesh")
        if mesh is not None:
            points = np.asarray(
                [
                    [float(v.get(k)) for k in ("x", "y", "z")]
                    for v in mesh.find(f"{{{CORE}}}vertices")
                ]
            )
            points = (np.column_stack((points, np.ones(len(points)))) @ matrix)[
                :, :3
            ] * factor
            faces, regions = [], []
            for t in mesh.find(f"{{{CORE}}}triangles"):
                faces.append([int(t.get(k)) for k in ("v1", "v2", "v3")])
                pid = t.get("pid", obj.get("pid"))
                index = int(t.get("p1", obj.get("pindex", "0")))
                if native_slots:
                    encoded = next(
                        (
                            v
                            for k, v in t.attrib.items()
                            if k.rsplit("}", 1)[-1]
                            in ("paint_color", "mmu_segmentation")
                        ),
                        "",
                    )
                    regions.append(
                        ("paint", remap_paint(encoded, default, native_slots))
                    )
                elif pid is not None:
                    label, color = tables[name, pid][index]
                    regions.append(label if label in mapping else color)
                else:
                    regions.append(None)
            faces = np.asarray(faces)
            if np.linalg.det(matrix[:3, :3]) < 0:
                if native_slots:
                    raise ValueError(
                        "Mirrored painted geometry needs a production check"
                    )
                faces = faces[:, [0, 2, 1]]
            if not len(faces) or faces.min() < 0 or faces.max() >= len(points):
                raise ValueError("Invalid triangle indices")
            yield points, faces, regions
        for comp in obj.findall(f"{{{CORE}}}components/{{{CORE}}}component"):
            target = next(
                (v for k, v in comp.attrib.items() if k.rsplit("}", 1)[-1] == "path"),
                None,
            )
            if target:
                if ":" in target or "\\" in target:
                    raise ValueError("Invalid external path")
                target = posixpath.normpath(
                    target.lstrip("/")
                    if target.startswith("/")
                    else posixpath.join(posixpath.dirname(name), target)
                )
            yield from walk(
                target or name,
                comp.get("objectid"),
                transform(comp.get("transform")) @ matrix,
                ancestors | {key},
                default,
                oid,
            )

    for item in models[main].find(f"{{{CORE}}}build"):
        if item.get("printable", "1") not in ("1", "true"):
            raise ValueError("Non-printable build item needs review")
        yield from walk(
            main, item.get("objectid"), transform(item.get("transform")), set()
        )


def prepare_project(source, item, materials, destination):
    """Flatten validated geometry/transforms, preserve each painted triangle, discard customer settings."""
    import numpy as np
    import trimesh

    source = Path(source)
    if hashlib.sha256(source.read_bytes()).hexdigest() != item["sha256"]:
        raise ValueError("File digest changed")
    if item["analysis"].get("reviewReasons") and any(
        r != "topology" for r in item["analysis"]["reviewReasons"]
    ):
        raise ValueError("Model needs a production check")
    selected = item["options"]["filaments"]
    if not 1 <= len(selected) <= 4:
        raise ValueError("Invalid filament count")
    palette = {m["id"]: m for m in materials}
    slots = {f: i + 1 for i, f in enumerate(selected)}
    mapping = item["options"].get("colorMap", {})
    if item["format"] == "3mf":
        native_slots = (
            {int(k.removeprefix("bambu-slot-")): slots[v] for k, v in mapping.items()}
            if item["analysis"].get("previewFormat") == "3mf"
            else None
        )
        geometry_parts = list(read_3mf(source, mapping, native_slots))
    else:
        scene = trimesh.load(source, file_type="stl", force="scene", process=False)
        geometry_parts = []
        for node in scene.graph.nodes_geometry:
            transform, name = scene.graph[node]
            geometry = scene.geometry[name]
            geometry_parts.append(
                (
                    trimesh.transform_points(geometry.vertices, transform),
                    geometry.faces,
                    [None] * len(geometry.faces),
                )
            )
    model = ET.Element("model", {"xmlns": CORE, "unit": "millimeter"})
    # Select Bambu's project parser so paint and independent spool slots survive import.
    ET.SubElement(model, "metadata", {"name": "Application"}).text = (
        "BambuStudio-02.09.02.62"
    )
    ET.SubElement(model, "metadata", {"name": "BambuStudio:3mfVersion"}).text = "1"
    resources = ET.SubElement(model, "resources")
    obj = ET.SubElement(resources, "object", {"id": "1", "type": "model"})
    mesh = ET.SubElement(obj, "mesh")
    vertices = ET.SubElement(mesh, "vertices")
    triangles = ET.SubElement(mesh, "triangles")
    offset = 0
    for points, faces, regions in geometry_parts:
        if not np.isfinite(points).all():
            raise ValueError("Invalid coordinates")
        for point in points:
            ET.SubElement(
                vertices,
                "vertex",
                dict(zip(("x", "y", "z"), (format(float(v), ".12g") for v in point))),
            )
        for n, face in enumerate(faces):
            if isinstance(regions[n], tuple):
                paint = regions[n][1]
            else:
                filament = mapping.get(regions[n])
                if not filament:
                    if len(selected) != 1:
                        raise ValueError("Could not preserve a colour region")
                    filament = selected[0]
                slot = slots[filament]
                paint = {1: "4", 2: "8", 3: "0C", 4: "1C"}[slot]
            ET.SubElement(
                triangles,
                "triangle",
                {
                    **{f"v{i+1}": str(int(v) + offset) for i, v in enumerate(face)},
                    "paint_color": paint,
                },
            )
        offset += len(points)
    if not offset or len(triangles) > 2_000_000:
        raise ValueError("Invalid geometry size")
    build = ET.SubElement(model, "build")
    for _ in range(item["quantity"]):
        ET.SubElement(build, "item", {"objectid": "1"})
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr(
            "3D/3dmodel.model",
            ET.tostring(model, encoding="utf-8", xml_declaration=True),
        )
        z.writestr(
            "Metadata/model_settings.config",
            '<config><object id="1"><metadata key="extruder" value="1"/><part id="1" subtype="normal_part"/></object></config>',
        )
        z.writestr(
            "Metadata/project_settings.config",
            json.dumps({"filament_colour": [palette[f]["hex"] for f in selected]}),
        )
        z.writestr(
            "_rels/.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>',
        )
        z.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>',
        )


def estimate_local(source, job):
    """Slice generated geometry on the file host; always remove the working copy."""
    if not re.fullmatch("[a-f0-9]{64}", job["fingerprint"]):
        raise ValueError("Invalid job fingerprint")
    root = Path(
        os.getenv("SHOP_SLICER_ROOT", "/home/ubuntu/print-studio-slicer")
    ).resolve()
    jobs = root / "jobs"
    jobs.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory = jobs / secrets.token_hex(32)
    directory.mkdir(mode=0o700)
    try:
        package = directory / "input.3mf"
        config = directory / "job.json"
        prepare_project(source, job["item"], job["materials"], package)
        config.write_text(
            json.dumps(
                {
                    "preset": job["item"]["options"].get("preset") or "standard",
                    "materials": job["materials"],
                    "quantity": job["item"]["quantity"],
                }
            )
        )
        os.chmod(package, 0o600)
        os.chmod(config, 0o600)
        runner = Path(__file__).resolve().parents[1] / "scripts/shop_slice_runner.py"
        with subprocess.Popen(
            [sys.executable, str(runner), str(directory), "--cleanup"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        ) as process:
            try:
                output, error = process.communicate(timeout=900)
            except BaseException:
                # Kill the whole local job, including Xvfb and the slicer.
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.communicate()
                raise
            if process.returncode:
                raise subprocess.CalledProcessError(
                    process.returncode, process.args, output, error
                )
        result = json.loads(output)
        if result.get("state") != "ready":
            raise ValueError("Slicer did not produce a complete estimate")
        return result["result"]
    finally:
        shutil.rmtree(directory, ignore_errors=True)
