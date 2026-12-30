"""Local Bambu Studio runner. Receives generated geometry, never customer presets/G-code."""

import fcntl
import json
import math
import os
from pathlib import Path
import re
import resource
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(os.getenv("SHOP_SLICER_ROOT", "/home/ubuntu/print-studio-slicer")).resolve()
BUNDLE = ROOT / "runtime"
PROFILES = BUNDLE / "share/BambuStudio/profiles/BBL"
# Pin the ARM build to the same version as its local profile bundle.
FLATPAK_COMMIT = "9c91eb7a738de202bb957890650df1c4cbb2419b6f3cd258efc641bd142ff9cc"
PRESETS = {
    "standard": ("Standard", "0.20mm Standard @BBL A1"),
    "fine": ("Fine Detail", "0.12mm Fine @BBL A1"),
    "strong": ("Strong", "0.20mm Strength @BBL A1"),
}


def resolve(kind, name, stack=()):
    if name in stack or len(stack) > 20 or "/" in name or "\\" in name:
        raise ValueError("Invalid profile inheritance")
    data = json.loads((PROFILES / kind / (name + ".json")).read_text())
    merged = (
        resolve(kind, data["inherits"], stack + (name,)) if data.get("inherits") else {}
    )
    for include in data.get("include", []):
        merged.update(resolve(kind, include, stack + (name,)))
    merged.update(
        {
            k: v
            for k, v in data.items()
            if k not in ("inherits", "include", "description")
        }
    )
    return merged


def parse_usage(path, materials, expected_quantity=None):
    """Use slicer's per-filament totals: includes model, supports, flushing and tower."""
    with zipfile.ZipFile(path) as z:
        config = ET.fromstring(z.read("Metadata/slice_info.config"))
        usage = [0] * len(materials)
        plates = config.findall(".//plate")
        if not plates:
            raise ValueError("Missing slice results")
        if (
            expected_quantity is not None
            and sum(len(p.findall("object")) for p in plates) != expected_quantity
        ):
            raise ValueError("Slicer did not include every requested copy")
        for plate in plates:
            if any(o.get("skipped") == "true" for o in plate.findall("object")):
                raise ValueError("Slicer skipped model geometry")
            filaments = plate.findall("filament")
            if not filaments:
                raise ValueError("Missing filament totals")
            for filament in filaments:
                slot = int(filament.attrib["id"]) - 1
                grams = float(filament.attrib["used_g"])
                if (
                    not 0 <= slot < len(materials)
                    or not math.isfinite(grams)
                    or grams < 0
                ):
                    raise ValueError("Invalid filament totals")
                usage[slot] += round(grams * 1000)
        result = [
            {"filamentId": m["id"], "milligrams": mg}
            for m, mg in zip(materials, usage)
            if mg > 0
        ]
        if not result:
            raise ValueError("Empty estimate")
        return result


def run(directory):
    directory = Path(directory).resolve()
    if directory.parent != ROOT / "jobs" or not re.fullmatch(
        "[a-f0-9]{64}", directory.name
    ):
        raise ValueError("Invalid job directory")
    config = json.loads((directory / "job.json").read_text())
    materials = config["materials"]
    if not 1 <= len(materials) <= 4 or config["preset"] not in PRESETS:
        raise ValueError("Unsupported print configuration")
    machine = resolve("machine", "Bambu Lab A1 0.4 nozzle")
    process = resolve("process", PRESETS[config["preset"]][1])
    # Automatic supports are included; preserve geometry and the supplied orientation.
    process.update(
        {
            "enable_support": "1",
            "support_type": "normal(auto)",
            "enable_prime_tower": "1" if len(materials) > 1 else "0",
        }
    )
    paths, filament_profiles = [], []
    for i, m in enumerate(materials):
        kind = m["material"].upper()
        if "PLA" in kind:
            name = (
                "Bambu PLA Basic @BBL A1"
                if "BAMBU" in kind and "BASIC" in kind
                else "Generic PLA @BBL A1"
            )
        elif "PETG" in kind and len(materials) == 1:
            name = "Generic PETG @BBL A1"
        else:
            raise ValueError("Material combination needs production review")
        filament = resolve("filament", name)
        filament["filament_colour"] = [m["hex"]]
        filament_profiles.append(filament)
        file = directory / f"filament{i}.json"
        file.write_text(json.dumps(filament))
        paths.append(str(file))
    machine_path, process_path = directory / "machine.json", directory / "process.json"
    machine_path.write_text(json.dumps(machine))
    process_path.write_text(json.dumps(process))
    # Bambu's project importer reads these before CLI overrides are applied.
    # A palette-only project dereferences missing profile IDs in its native CLI.
    project_settings = {**machine, **process}
    for key in {k for profile in filament_profiles for k in profile}:
        values = [profile.get(key) for profile in filament_profiles]
        if all(isinstance(v, list) and v for v in values):
            project_settings[key] = [v[0] for v in values]
    project_settings.update(
        {
            "printer_settings_id": machine["name"],
            "print_settings_id": process["name"],
            "filament_settings_id": [p["name"] for p in filament_profiles],
            "filament_colour": [m["hex"] for m in materials],
            "curr_bed_type": "Textured PEI Plate",
        }
    )
    input_path = directory / "input.3mf"
    with zipfile.ZipFile(input_path) as source:
        entries = {n: source.read(n) for n in source.namelist()}
    entries["Metadata/project_settings.config"] = json.dumps(project_settings).encode()
    model_config = ET.fromstring(entries["Metadata/model_settings.config"])
    plate = ET.SubElement(model_config, "plate")
    ET.SubElement(plate, "metadata", {"key": "plater_id", "value": "1"})
    ET.SubElement(plate, "metadata", {"key": "locked", "value": "false"})
    for index in range(config["quantity"]):
        instance = ET.SubElement(plate, "model_instance")
        for key, value in (
            ("object_id", 1),
            ("instance_id", index),
            ("identify_id", index + 1),
        ):
            ET.SubElement(instance, "metadata", {"key": key, "value": str(value)})
    entries["Metadata/model_settings.config"] = ET.tostring(model_config)
    with zipfile.ZipFile(
        directory / "job.3mf", "w", compression=zipfile.ZIP_DEFLATED
    ) as target:
        for name, data in entries.items():
            target.writestr(name, data)
    command = [
        "xvfb-run",
        "-a",
        "flatpak",
        "--user",
        "run",
        "--commit=" + FLATPAK_COMMIT,
        "--sandbox",
        "--die-with-parent",
        "--no-session-bus",
        "--no-a11y-bus",
        "--no-documents-portal",
        "--socket=x11",
        "--share=ipc",
        "--unshare=network",
        "--filesystem=" + str(ROOT),
        "--env=OMP_NUM_THREADS=1",
        "--env=TBB_NUM_THREADS=1",
        "--env=LIBGL_ALWAYS_SOFTWARE=1",
        "--env=LC_ALL=C.UTF-8",
        "--command=bambu-studio",
        "com.bambulab.BambuStudio",
        "--debug",
        "2",
        "--load-settings",
        str(machine_path) + ";" + str(process_path),
        "--load-filaments",
        ";".join(paths),
        "--filament-colour",
        ";".join(m["hex"] for m in materials),
        "--curr-bed-type",
        "Textured PEI Plate",
        "--slice",
        "0",
        "--arrange",
        "1",
        "--orient",
        "0",
        "--ensure-on-bed",
        "--allow-multicolor-oneplate",
        "--export-3mf",
        str(directory / "output.3mf"),
        str(directory / "job.3mf"),
    ]
    env = {
        **os.environ,
        "OMP_NUM_THREADS": "1",
        "TBB_NUM_THREADS": "1",
        "LIBGL_ALWAYS_SOFTWARE": "1",
        "XDG_CONFIG_HOME": str(ROOT / "config"),
    }

    def limits():
        os.nice(10)
        os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
        resource.setrlimit(resource.RLIMIT_CPU, (600, 610))
        resource.setrlimit(resource.RLIMIT_FSIZE, (500_000_000, 500_000_000))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    with (ROOT / "runner.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with (directory / "slicer.log").open("w") as log:
            subprocess.run(
                command,
                cwd=BUNDLE,
                env=env,
                stdout=log,
                stderr=log,
                check=True,
                timeout=720,
                preexec_fn=limits,
            )
    usage = parse_usage(directory / "output.3mf", materials, config["quantity"])
    return {
        "state": "ready",
        "result": {
            "printer": "Bambu Lab A1",
            "nozzleMm": 0.4,
            "preset": PRESETS[config["preset"]][0],
            "slicerVersion": "2.9.2.62",
            "quantity": config["quantity"],
            "filamentUsage": usage,
            "totalMilligrams": sum(u["milligrams"] for u in usage),
        },
    }


if __name__ == "__main__":
    try:
        print(json.dumps(run(sys.argv[1])))
    except Exception as error:
        print(json.dumps({"state": "unavailable", "reason": type(error).__name__}))
        sys.exit(1)
    finally:
        if len(sys.argv) > 2 and sys.argv[2] == "--cleanup":
            directory = Path(sys.argv[1]).resolve()
            if directory.parent == ROOT / "jobs" and re.fullmatch(
                "[a-f0-9]{64}", directory.name
            ):
                shutil.rmtree(directory, ignore_errors=True)
