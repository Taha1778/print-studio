"""One serial private slicing worker; independent of upload checks and agent rounds."""

import os
from pathlib import Path
import re
import time
from functools import partial
from shop_worker import request as worker_request
from shop_slicer import estimate_local

request = partial(worker_request, timeout=90)


def process_one():
    job = request("estimate-claim", "POST", {})
    if not job:
        return False
    item = job["item"]
    try:
        if not re.fullmatch(r"[\w-]+", item["id"]) or item["format"] not in (
            "stl",
            "3mf",
        ):
            raise ValueError("Invalid file reference")
        source = Path(os.environ["SHOP_FILES_PATH"]) / (
            item["id"] + "." + item["format"]
        )
        result = estimate_local(source, job)
        request(
            "estimate-finish/" + item["id"],
            "POST",
            {"fingerprint": job["fingerprint"], "state": "ready", "result": result},
        )
    except Exception as error:
        print("Slicing estimate unavailable:", type(error).__name__, flush=True)
        request(
            "estimate-finish/" + item["id"],
            "POST",
            {"fingerprint": job["fingerprint"], "state": "unavailable", "result": {}},
        )
    return True


if __name__ == "__main__":
    while True:
        try:
            if not process_one():
                time.sleep(60)
        except Exception as error:
            print("Estimate worker waiting:", type(error).__name__, flush=True)
            time.sleep(60)
