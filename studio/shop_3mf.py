"""Read Bambu colour assignments into a separate standard-3MF preview.

Original files are never rewritten. Paint decoding follows Bambu Studio's
TriangleSelector / FacetsAnnotation wire format (see docs/3MF-COLORS.md).
"""

import io
import json
import math
import pathlib
import posixpath
import re
import zipfile
import xml.etree.ElementTree as ET

import numpy as np

CORE = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
PROD = "http://schemas.microsoft.com/3dmanufacturing/production/2015/06"
MAX_TRIANGLES = 2_000_000


def paint_facets(points, encoded, default_slot):
    """Yield (triangle points, 1-based filament slot), preserving split regions."""
    if not encoded:
        yield points, default_slot
        return
    if len(encoded) > 1_000_000 or not re.fullmatch(r"[0-9A-Fa-f]+", encoded):
        raise ValueError("The painted colour data is invalid.")
    codes = [int(c, 16) for c in reversed(encoded)]
    cursor = 0
    emitted = 0

    def nibble():
        nonlocal cursor
        if cursor >= len(codes):
            raise ValueError("The painted colour data is incomplete.")
        result = codes[cursor]
        cursor += 1
        return result

    def visit(p, depth):
        nonlocal emitted
        if depth > 100:
            raise ValueError("This painted model needs a manual colour check.")
        code = nibble()
        splits, side = code & 3, code >> 2
        if not splits:
            state = side
            if side == 3:
                state = 3
                while True:
                    extra = nibble()
                    state += extra
                    if extra != 15:
                        break
            emitted += 1
            if emitted > MAX_TRIANGLES:
                raise ValueError(
                    "This painted model is too complex for online preview."
                )
            yield p, state or default_slot
            return
        if side > 2 or (splits == 3 and side):
            raise ValueError("The painted colour data has an invalid subdivision.")
        a, b, c = p[side], p[(side + 1) % 3], p[(side + 2) % 3]
        ab, bc, ca = (a + b) / 2, (b + c) / 2, (c + a) / 2
        if splits == 1:
            children = [(a, b, bc), (bc, c, a)]
        elif splits == 2:
            children = [(a, ab, ca), (ab, b, ca), (b, c, ca)]
        else:
            children = [(a, ab, ca), (ab, b, bc), (bc, c, ca), (ab, bc, ca)]
        # Serialized tree visits the last child first.
        for child in reversed(children):
            yield from visit(np.asarray(child), depth + 1)

    yield from visit(np.asarray(points, dtype=float), 0)
    if cursor != len(codes):
        raise ValueError("The painted colour data contains trailing subdivisions.")


def make_bambu_preview(archive):
    """Return (preview bytes, used regions), or None for non-Bambu colour data.

    Caller validates archive/XML safety and total uncompressed size first.
    Flattening resolves component instances, transforms and object/part defaults.
    """
    names = archive.namelist()
    settings_name = next(
        (n for n in names if n.lower() == "metadata/project_settings.config"), None
    )
    model_settings_name = next(
        (n for n in names if n.lower() == "metadata/model_settings.config"), None
    )
    if not settings_name:
        return None
    settings = json.loads(archive.read(settings_name))
    palette = settings.get("filament_colour", settings.get("filament_color", []))
    if not palette:
        return None
    if not isinstance(palette, list) or any(
        not isinstance(c, str)
        or not re.fullmatch(r"#[0-9A-Fa-f]{6}(?:[0-9A-Fa-f]{2})?", c)
        for c in palette
    ):
        raise ValueError("This project's filament colours could not be read.")
    models = {
        n: ET.fromstring(archive.read(n)) for n in names if n.lower().endswith(".model")
    }
    if not models:
        raise ValueError("This project does not contain model geometry.")
    root_name = next((n for n in models if n.lower() == "3d/3dmodel.model"), None)
    if not root_name:
        raise ValueError("This project's model reference could not be read.")
    units = {r.get("unit", "millimeter") for r in models.values()}
    factors = {
        "micron": 0.001,
        "millimeter": 1,
        "centimeter": 10,
        "inch": 25.4,
        "foot": 304.8,
        "meter": 1000,
    }
    if len(units) != 1 or next(iter(units)) not in factors:
        raise ValueError("This project's model units need a manual check.")
    factor = factors[next(iter(units))]
    objects = {
        (n, o.get("id")): o
        for n, r in models.items()
        for o in r.findall(f"{{{CORE}}}resources/{{{CORE}}}object")
    }
    defaults, parts = {}, {}
    modifiers = set()

    def metadata(node):
        return {
            e.get("key"): e.get("value")
            for e in node.findall("metadata")
            if e.get("key")
        }

    def slot(value, inherited):
        if value is None:
            return inherited
        result = int(value)
        return inherited if result == 0 else result

    if model_settings_name:
        config = ET.fromstring(archive.read(model_settings_name))
        for o in config.findall("object"):
            defaults[o.get("id")] = slot(metadata(o).get("extruder"), 1)
            for part in o.findall("part"):
                subtype = part.get("subtype", "normal_part")
                if subtype == "modifier_part" and metadata(part).get("extruder") in (
                    None,
                    "0",
                ):
                    # Slicer setting volumes are not printable solids. Preserve
                    # their settings in the untouched original for production.
                    modifiers.add((o.get("id"), part.get("id")))
                elif subtype not in ("normal_part", ""):
                    raise ValueError(
                        "This project's negative or colour-modifier parts need a manual check."
                    )
                parts[(o.get("id"), part.get("id"))] = slot(
                    metadata(part).get("extruder"), defaults[o.get("id")]
                )

    # Standard material tables already have a tested native rendering path.
    # Do not replace their assigned face colours with Bambu defaults.
    has_standard_colors = any(
        e.tag.rsplit("}", 1)[-1] in ("basematerials", "colorgroup")
        for r in models.values()
        for e in r.iter()
    )
    if has_standard_colors:
        has_paint = any(
            k.rsplit("}", 1)[-1] in ("paint_color", "mmu_segmentation")
            for r in models.values()
            for e in r.iter()
            for k in e.attrib
        )
        if has_paint:
            raise ValueError("This project's mixed colour formats need a manual check.")
        if modifiers:
            raise ValueError(
                "This project combines standard colours with slicer modifiers and needs a manual check."
            )
        return None

    def transform(text):
        if not text:
            return np.eye(4)
        vals = np.asarray([float(v) for v in text.split()])
        if len(vals) != 12 or not np.isfinite(vals).all():
            raise ValueError("This project has an invalid object transform.")
        m = np.eye(4)
        m[:, :3] = vals.reshape(4, 3)
        return m

    output_vertices, output_faces = [], []
    used = set()
    visited = 0

    def walk(name, oid, matrix, inherited, ancestors, parent=None):
        nonlocal visited
        if (parent, oid) in modifiers:
            return
        key = (name, oid)
        visited += 1
        if key in ancestors or len(ancestors) > 100 or visited > 100_000:
            raise ValueError("This project has invalid or excessive object references.")
        if key not in objects:
            raise ValueError("This project references missing geometry.")
        obj = objects[key]
        base_default = defaults.get(oid, inherited) if name == root_name else inherited
        default = parts.get((parent, oid), base_default)
        mesh = obj.find(f"{{{CORE}}}mesh")
        if mesh is not None:
            vertices = np.asarray(
                [
                    [float(v.get(k)) for k in ("x", "y", "z")]
                    for v in mesh.findall(f"{{{CORE}}}vertices/{{{CORE}}}vertex")
                ]
            )
            if (
                len(vertices.shape) != 2
                or vertices.shape[1] != 3
                or not np.isfinite(vertices).all()
            ):
                raise ValueError("This project has invalid model coordinates.")
            for t in mesh.findall(f"{{{CORE}}}triangles/{{{CORE}}}triangle"):
                idx = [int(t.get(k)) for k in ("v1", "v2", "v3")]
                if min(idx) < 0 or max(idx) >= len(vertices):
                    raise ValueError("This project has invalid triangle references.")
                paint = next(
                    (
                        v
                        for k, v in t.attrib.items()
                        if k.rsplit("}", 1)[-1] in ("paint_color", "mmu_segmentation")
                    ),
                    "",
                )
                for triangle, selected in paint_facets(vertices[idx], paint, default):
                    if not 1 <= selected <= len(palette):
                        raise ValueError(
                            "This project's painted colour references a missing filament."
                        )
                    if len(output_faces) >= MAX_TRIANGLES:
                        raise ValueError(
                            "This project is too complex for online preview."
                        )
                    coords = np.column_stack((triangle, np.ones(3))) @ matrix
                    coords = coords[:, :3] * factor
                    if not np.isfinite(coords).all():
                        raise ValueError("This project has invalid model coordinates.")
                    if np.linalg.det(matrix[:3, :3]) < 0:
                        coords = coords[[0, 2, 1]]
                    start = len(output_vertices)
                    output_vertices.extend(coords.tolist())
                    output_faces.append((start, start + 1, start + 2, selected))
                    used.add(selected)
        for comp in obj.findall(f"{{{CORE}}}components/{{{CORE}}}component"):
            target = comp.get(f"{{{PROD}}}path")
            if target:
                if ":" in target or "\\" in target:
                    raise ValueError(
                        "This project has an invalid external model reference."
                    )
                target = posixpath.normpath(
                    target.lstrip("/")
                    if target.startswith("/")
                    else posixpath.join(posixpath.dirname(name), target)
                )
            else:
                target = name
            walk(
                target,
                comp.get("objectid"),
                transform(comp.get("transform")) @ matrix,
                default,
                ancestors | {key},
                oid,
            )

    build = models[root_name].find(f"{{{CORE}}}build")
    if build is None:
        raise ValueError("This project does not contain a printable build.")
    for item in build.findall(f"{{{CORE}}}item"):
        walk(
            root_name, item.get("objectid"), transform(item.get("transform")), 1, set()
        )
    if not output_faces:
        raise ValueError("This project does not contain model geometry.")
    if len(used) > 4:
        raise ValueError(
            "This model uses more than four assigned filaments. Please contact us."
        )
    regions = [
        {
            "id": f"bambu-slot-{i}",
            "color": palette[i - 1][:7].lower(),
            "label": f"Original filament {i}",
        }
        for i in sorted(used)
    ]
    material_indices = {i: n for n, i in enumerate(sorted(used))}
    model = ET.Element("model", {"xmlns": CORE, "unit": "millimeter"})
    resources = ET.SubElement(model, "resources")
    materials = ET.SubElement(resources, "basematerials", {"id": "1"})
    for r in regions:
        ET.SubElement(materials, "base", {"name": r["id"], "displaycolor": r["color"]})
    obj = ET.SubElement(resources, "object", {"id": "2", "type": "model"})
    mesh = ET.SubElement(obj, "mesh")
    vertices = ET.SubElement(mesh, "vertices")
    for v in output_vertices:
        ET.SubElement(
            vertices,
            "vertex",
            dict(zip(("x", "y", "z"), (format(x, ".12g") for x in v))),
        )
    triangles = ET.SubElement(mesh, "triangles")
    for a, b, c, selected in output_faces:
        ET.SubElement(
            triangles,
            "triangle",
            {
                "v1": str(a),
                "v2": str(b),
                "v3": str(c),
                "pid": "1",
                "p1": str(material_indices[selected]),
            },
        )
    build = ET.SubElement(model, "build")
    ET.SubElement(build, "item", {"objectid": "2"})
    data = ET.tostring(model, encoding="utf-8", xml_declaration=True)
    if len(data) > 300_000_000:
        raise ValueError("This project's preview is too large for online processing.")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("3D/3dmodel.model", data)
        z.writestr(
            "_rels/.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>',
        )
        z.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>',
        )
    return out.getvalue(), regions, (["slicer_modifiers"] if modifiers else [])
