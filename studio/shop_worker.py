"""Single bounded processor for private model files on the website host. No repairs."""

import hashlib, json, os, pathlib, re, time, urllib.request, zipfile, xml.etree.ElementTree as ET, subprocess, sys, io
import numpy as np
import trimesh

MAX_BYTES = 100_000_000
MAX_EXPANDED = 300_000_000
MAX_TRIANGLES = 2_000_000


class Rejected(ValueError):
    pass


def inspect_model(path, fmt):
    source_colors = set()
    source_regions = []
    preview_data = None
    has_paint = False
    review_reasons = []
    if fmt == "3mf":
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
            if len({i.filename for i in infos}) != len(infos):
                raise Rejected(
                    "This 3MF contains duplicate package entries. Please contact us."
                )
            if len(infos) > 2048 or sum(i.file_size for i in infos) > MAX_EXPANDED:
                raise Rejected(
                    "This 3MF is too complex for online processing. Please contact us."
                )
            for i in infos:
                if (
                    i.flag_bits & 1
                    or i.filename.startswith(("/", "\\"))
                    or ".."
                    in pathlib.PurePosixPath(i.filename.replace("\\", "/")).parts
                    or i.file_size > MAX_EXPANDED
                ):
                    raise Rejected(
                        "This 3MF package is not supported. Please contact us."
                    )
                if i.filename.lower().endswith((".model", ".config", ".xml")):
                    data = archive.read(i)
                    if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
                        raise Rejected("This file contains unsupported model data.")
                    # Bambu project settings may be JSON rather than XML.
                    # They are retained in the original, not interpreted as geometry.
                    if i.filename.lower().endswith(
                        ".config"
                    ) and not data.lstrip().startswith(b"<"):
                        continue
                    root = ET.fromstring(data)
                    if i.filename.lower().endswith(".model"):
                        namespaces = dict(
                            value
                            for _, value in ET.iterparse(
                                io.BytesIO(data), events=["start-ns"]
                            )
                        )
                        for key in root.attrib.get("requiredextensions", "").split():
                            uri = namespaces.get(key, "")
                            if uri not in {
                                "http://schemas.microsoft.com/3dmanufacturing/material/2015/02",
                                "http://schemas.microsoft.com/3dmanufacturing/production/2015/06",
                            }:
                                raise Rejected(
                                    "This 3MF uses features we cannot verify online yet. Please contact us."
                                )
                        for element in root.iter():
                            tag = element.tag.rsplit("}", 1)[-1]
                            if tag == "texture2d":
                                raise Rejected(
                                    "This textured 3MF needs a manual color check. Please contact us."
                                )
                            color = (
                                element.attrib.get("displaycolor")
                                if tag == "base"
                                else (
                                    element.attrib.get("color")
                                    if tag == "color"
                                    else None
                                )
                            )
                            if color and re.fullmatch(
                                r"#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?", color
                            ):
                                source_colors.add(color[:7].lower())
                            if tag == "triangle":
                                indices = {
                                    element.attrib[k]
                                    for k in ("p1", "p2", "p3")
                                    if k in element.attrib
                                }
                                if len(indices) > 1:
                                    raise Rejected(
                                        "This 3MF uses blended colors. Please contact us for a manual color check."
                                    )
                        if len(source_colors) > 4:
                            raise Rejected(
                                "We can print up to four colors per piece online. Please contact us about this model."
                            )
                        has_paint |= any(
                            k.rsplit("}", 1)[-1] in ("paint_color", "mmu_segmentation")
                            for e in root.iter()
                            for k in e.attrib
                        )
            from shop_3mf import make_bambu_preview

            try:
                converted = make_bambu_preview(archive)
            except ValueError as error:
                raise Rejected(str(error))
            if converted:
                preview_data, source_regions, review_reasons = converted
                source_colors = {r["color"] for r in source_regions}
            elif has_paint:
                raise Rejected(
                    "This project's painted colours need a manual check. Please contact us."
                )
    try:
        scene = trimesh.load(
            io.BytesIO(preview_data) if preview_data else path,
            file_type=fmt,
            force="scene",
            process=False,
        )
    except Exception:
        raise Rejected(
            "We could not read a printable model from this file. Please contact us."
        )
    meshes = list(scene.geometry.values())
    if not meshes:
        raise Rejected("This file does not contain a model we can print.")
    triangles = sum(len(m.faces) for m in meshes)
    if not triangles or triangles > MAX_TRIANGLES:
        raise Rejected(
            "This model is too complex for online processing. Please contact us."
        )
    if any(not np.isfinite(m.vertices).all() for m in meshes):
        raise Rejected("This file has invalid model coordinates. Please contact us.")

    def closed(mesh):
        # Exact-coordinate topology check only; original geometry is never repaired or rewritten.
        vertices, inverse = np.unique(mesh.vertices, axis=0, return_inverse=True)
        topology = trimesh.Trimesh(
            vertices=vertices, faces=inverse[mesh.faces], process=False
        )
        return topology.is_watertight

    # Topology alone cannot establish slicer printability. Preserve the file and
    # pass uncertain geometry to the production service for review, not rejection.
    if any(not closed(m) for m in meshes):
        review_reasons.append("topology")
    # Trimesh normalizes declared 3MF units; verify its metadata before trusting a result.
    scale = 1
    if fmt == "3mf":
        units = scene.units
        if units and units != "mm":
            try:
                scale = trimesh.units.unit_conversion(units, "mm")
            except Exception:
                raise Rejected(
                    "This file uses unsupported model units. Please contact us."
                )
    bounds = np.asarray(scene.extents) * scale
    if len(bounds) != 3 or not np.isfinite(bounds).all() or any(bounds <= 0):
        raise Rejected("This model does not have a valid printable size.")
    if max(bounds) > 256:
        review_reasons.append("printer_fit")
    if preview_data:
        preview = pathlib.Path(path).with_suffix(".preview.3mf")
        temporary = preview.with_suffix(".tmp")
        with temporary.open("wb") as stream:
            os.chmod(temporary, 0o600)
            stream.write(preview_data)
        temporary.replace(preview)
    return {
        "previewFormat": "3mf" if preview_data else None,
        "sourceRegions": source_regions,
        "triangles": triangles,
        "boundsMm": [round(float(v), 5) for v in bounds],
        "sourceUnit": "millimeter" if fmt == "stl" else scene.units or "millimeter",
        "normalizerVersion": "3",
        "printability": "needs_review" if review_reasons else "unchecked",
        "reviewReasons": review_reasons,
        "objects": len(meshes),
        "sourceColors": sorted(source_colors),
    }


def request(path, method="GET", body=None, timeout=30):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(
        os.environ["SHOP_SERVICE_URL"] + "/internal/shop/v1/worker/" + path,
        data=data,
        method=method,
        headers={
            "Authorization": "Bearer " + os.environ["SHOP_SERVICE_KEY"],
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(r, timeout=timeout) as response:
        return json.load(response)["data"]


def process_one():
    job = request("claim", "POST", {})
    if not job:
        return False
    directory = pathlib.Path(os.environ["SHOP_FILES_PATH"])
    file = directory / (job["item_id"] + "." + job["format"])
    try:
        if not re.fullmatch(r"[\w-]+", job["item_id"]) or job["format"] not in (
            "stl",
            "3mf",
        ):
            raise Rejected("Invalid file reference.")
        if not file.is_file() or file.stat().st_size != job["bytes"]:
            raise Rejected("The uploaded file is incomplete. Please upload it again.")
        sha = hashlib.sha256()
        with file.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                sha.update(chunk)
        if sha.hexdigest() != job["sha256"]:
            raise Rejected(
                "The uploaded file could not be verified. Please upload it again."
            )
        result = subprocess.run(
            [sys.executable, __file__, "--inspect", str(file), job["format"]],
            capture_output=True,
            text=True,
            timeout=120,
        )
        data = json.loads(result.stdout)
        if data.get("error"):
            raise Rejected(data["error"])
        analysis = data["analysis"]
        request("finish/" + job["id"], "POST", {"state": "ready", "analysis": analysis})
    except Rejected as e:
        request("finish/" + job["id"], "POST", {"state": "rejected", "error": str(e)})
    except Exception:
        request(
            "finish/" + job["id"],
            "POST",
            {
                "state": "failed",
                "error": "We could not finish checking this file. Please try again or contact us.",
            },
        )
    return True


def cleanup():
    directory = pathlib.Path(os.environ["SHOP_FILES_PATH"])
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    for job in request("deletions"):
        for ident in job["files"]:
            if not re.fullmatch(r"[\w-]+", ident):
                raise Rejected("Invalid deletion reference.")
            for file in directory.glob(ident + ".*"):
                if file.is_file():
                    file.unlink()
        request("deleted/" + job["id"], "POST", {})
    retained = set(request("retained"))
    for file in directory.iterdir():
        if (
            file.is_file()
            and file.name.split(".")[0] not in retained
            and time.time() - file.stat().st_mtime > 3600
        ):
            file.unlink()


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "--inspect":
    try:
        print(
            json.dumps(
                {"analysis": inspect_model(pathlib.Path(sys.argv[2]), sys.argv[3])}
            )
        )
    except Rejected as e:
        print(json.dumps({"error": str(e)}))
    except Exception:
        print(json.dumps({"error": "We could not read this model. Please contact us."}))
    raise SystemExit(0)
if __name__ == "__main__":
    last_cleanup = 0
    while True:
        try:
            if time.time() - last_cleanup > 60:
                cleanup()
                last_cleanup = time.time()
            if not process_one():
                time.sleep(5)
        except Exception:
            time.sleep(15)
