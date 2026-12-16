"""Choose a listed low-effort Gemini text model without changing Antigravity accounts."""
import subprocess
from subprocess import run as _list_models
import re
import threading
from time import monotonic

PREFERRED = "gemini-4-hydrogen-low"
_cache = {}
_lock = threading.Lock()


def choose_model(output):
    listed = {line.split("\t", 1)[0].strip().lower() for line in output.splitlines() if "\t" in line}
    if PREFERRED in listed:
        return PREFERRED
    efforts = {"none": 0, "minimal": 0, "low": 1, "medium": 2, "high": 3, "xhigh": 4, "max": 5}
    tiers = ({"nano", "lite"}, {"hydrogen", "flash"}, {"carbon", "text"}, {"argon", "pro"}, {"neon", "ultra"})
    unsuitable = {"image", "vision", "video", "audio", "tts", "embedding", "robotics", "live", "exp",
                  "experimental", "preview", "thought", "thinking", "computer", "search"}
    candidates = []
    for model in listed:
        match = re.fullmatch(r"gemini-(\d+)(?:[.-](\d+))?-([a-z][a-z0-9-]*)", model)
        if not match:
            continue
        parts = match[3].split("-")
        effort = efforts.get(parts[-1], 2)
        family = set(parts[:-1] if parts[-1] in efforts else parts)
        if family & unsuitable:
            continue
        tier = next((i for i, names in enumerate(tiers) if family & names), None)
        if tier is None:
            continue
        # Prefer the smallest known stable text family, then its smallest effort.
        # For otherwise equivalent choices prefer the newer generation.
        candidates.append((tier, effort, -int(match[1]), -int(match[2] or 0), model))
    return min(candidates)[-1] if candidates else None

def model_for(binary, env=None):
    if not binary:
        return PREFERRED
    key = (str(binary), (env or {}).get("HOME"), (env or {}).get("APPDATA"))
    with _lock:
        now = monotonic()
        current, expires = _cache.get(key, (PREFERRED, 0))
        if now < expires:
            return current
        try:
            result = _list_models([str(binary), "models"], env=env, stdin=subprocess.DEVNULL,
                                  capture_output=True, text=True, timeout=4, check=False)
            selected = choose_model(result.stdout or "") if result.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired):
            selected = None
        current = selected or current
        _cache[key] = (current, monotonic() + (300 if selected else 30))
        return current
