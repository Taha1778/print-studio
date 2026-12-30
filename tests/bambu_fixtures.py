"""Small Bambu-wire-format projects for backend and isolated browser tests."""

import json
import pathlib
import sys
import zipfile
import xml.etree.ElementTree as ET

CORE = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
PROD = "http://schemas.microsoft.com/3dmanufacturing/production/2015/06"
VERTICES = [
    (-10, -10, -10),
    (10, -10, -10),
    (10, 10, -10),
    (-10, 10, -10),
    (-10, -10, 10),
    (10, -10, 10),
    (10, 10, 10),
    (-10, 10, 10),
]
FACES = [
    (0, 2, 1),
    (0, 3, 2),
    (4, 5, 6),
    (4, 6, 7),
    (0, 1, 5),
    (0, 5, 4),
    (1, 2, 6),
    (1, 6, 5),
    (2, 3, 7),
    (2, 7, 6),
    (3, 0, 4),
    (3, 4, 7),
]


def project(path, painted=False, same_color=False, invalid_paint=None):
    palette = [
        "#C12E1F",
        "#C12E1F" if same_color else "#0A2989",
        "#FFFFFF",
        "#00AE42",
        "#FEC600",
    ]
    head = f'<model xmlns="{CORE}" xmlns:p="{PROD}" unit="millimeter" requiredextensions="p">'
    v = "".join(f'<vertex x="{x}" y="{y}" z="{z}"/>' for x, y, z in VERTICES)
    ts = []
    # These codes include unsplit, escaped-state and all subdivision shapes.
    paints = ["4", "8", "0C", "1C", "481", "4842", "480C1C3", "4", "8", "0C", "1C", "4"]
    for i, (a, b, c) in enumerate(FACES):
        attrs = f' paint_color="{invalid_paint or paints[i]}"' if painted else ""
        ts.append(f'<triangle v1="{a}" v2="{b}" v3="{c}"{attrs}/>')
    child = (
        head
        + f'<resources><object id="1" type="model"><mesh><vertices>{v}</vertices><triangles>{"".join(ts)}</triangles></mesh></object></resources><build/></model>'
    )
    second = (
        ""
        if painted
        else '<component objectid="3" p:path="/3D/Objects/parts.model" transform="1 0 0 0 1 0 0 0 1 25 0 0"/>'
    )
    if not painted:
        root = ET.fromstring(child)
        root.attrib.pop("requiredextensions", None)
        resources = root.find(f"{{{CORE}}}resources")
        import copy

        obj = copy.deepcopy(resources[0])
        obj.set("id", "3")
        resources.append(obj)
        # Keep the namespace names stable for the actual loader.
        ET.register_namespace("", CORE)
        ET.register_namespace("p", PROD)
        child = ET.tostring(root, encoding="unicode")
    main = (
        head
        + f'<resources><object id="2" type="model"><components><component objectid="1" p:path="/3D/Objects/parts.model"/>{second}</components></object></resources><build><item objectid="2" transform="1 0 0 0 1 0 0 0 1 5 8 10"/></build></model>'
    )
    config = '<config><object id="2"><metadata key="extruder" value="1"/><part id="1" subtype="normal_part"/><part id="3" subtype="normal_part"><metadata key="extruder" value="2"/></part></object></config>'
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("3D/3dmodel.model", main)
        z.writestr("3D/Objects/parts.model", child)
        z.writestr("Metadata/model_settings.config", config)
        z.writestr(
            "Metadata/project_settings.config", json.dumps({"filament_colour": palette})
        )
        z.writestr(
            "_rels/.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>',
        )
        z.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>',
        )


if __name__ == "__main__":
    project(pathlib.Path(sys.argv[1]), painted="--painted" in sys.argv)
