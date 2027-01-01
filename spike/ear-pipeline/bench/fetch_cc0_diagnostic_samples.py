"""Fetch only public-domain isolated guitar-note samples for diagnostic tests.
Pinned Meta Creative Audio repository; no songs, no other assets.
"""

import argparse
import concurrent.futures
import json
import re
import urllib.request
from pathlib import Path

from bench_real_sample_chords import manifest

COMMIT = "a35af6ccc89efbb119778d41d12db03ecafb3889"
BASE = f"https://raw.githubusercontent.com/facebookincubator/Meta-open-sound/{COMMIT}"


def fetch(url, path):
    if path.exists() and path.stat().st_size > 0:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(url, timeout=45) as f:
        data = f.read(15_000_000)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cache", required=True, type=Path)
    args = p.parse_args()
    cache = args.cache
    cache.mkdir(parents=True, exist_ok=True)
    (cache / "commit.txt").write_text(COMMIT + "\n")
    fetch(BASE + "/catalog.json", cache / "catalog.json")
    catalog = json.loads((cache / "catalog.json").read_text())
    for t in ("steel", "nylon"):
        identifier = f"meta-{t}-guitar"
        row = next(r for r in catalog["collections"] if r["id"] == identifier)
        if row["license"] != "CC0-1.0":
            raise RuntimeError("unexpected non-CC0 sample license")
        fetch(
            f"{BASE}/systems/instruments/{identifier}/{identifier}.sfz",
            cache / f"{t}.sfz",
        )
    cases = manifest(cache)
    assets = {(x["instrument"], x["file"]) for items in cases.values() for x in items}
    cal = []
    for t, needle in [("steel", "_Vel01_"), ("nylon", "_Vel02Pick_")]:
        bypitch = {}
        for line in (cache / f"{t}.sfz").read_text().splitlines():
            m = re.search(r"key=(\d+)\s+sample=(\S+)", line)
            if m:
                midi, name = int(m[1]), m[2]
                if 40 <= midi <= 76 and needle in name and midi not in bypitch:
                    bypitch[midi] = name
        if len(bypitch) != 37:
            raise RuntimeError("incomplete calibration manifest")
        cal.extend(
            {"instrument": t, "pitch": p, "file": name} for p, name in bypitch.items()
        )
    (cache / "calibration-request.json").write_text(json.dumps(cal, indent=2))
    calibration = {(x["instrument"], x["file"]) for x in cal}
    if assets & calibration:
        raise RuntimeError("training and test assets overlap")

    def download(item):
        t, name = item
        if not re.fullmatch(
            r"INSGuitar(?:Steel|Nylon)_String[A-Za-z0-9]+_Vel[A-Za-z0-9]+_[A-G]s?\d_01\.ogg",
            name,
        ):
            raise ValueError("not an isolated note filename")
        fetch(
            f"{BASE}/systems/instruments/meta-{t}-guitar/ogg/{name}", cache / t / name
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        list(ex.map(download, sorted(assets | calibration)))
    print(
        "isolated CC0 notes",
        len(assets),
        "test takes,",
        len(calibration),
        "calibration takes; disjoint",
    )


if __name__ == "__main__":
    main()
