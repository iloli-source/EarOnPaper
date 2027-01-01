"""A no-training physically constrained octave-veto diagnostic on a new CC0 guitar."""

import argparse
import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import soundfile as sf
from bench_blind_chords import PITCHES, SR, metric
from bench_external_poly_detector import infer
from bench_real_sample_chords import clip
from fetch_cc0_diagnostic_samples import fetch

from earpipe.contracts import QuantizedNote
from earpipe.services.ear.poly import detect_events_poly
from earpipe.services.notate.tab_playability import UnplayableTabError, solve_playable

BASE = "https://raw.githubusercontent.com/sfzinstruments/karoryfer.black-and-green-guitars/b3b3249d37dc977a1a297bd2dc053e6d9b6b805c"


def fixtures(root, out):
    cache = root / "gretsch-audit"
    cache.mkdir(exist_ok=True)
    fetch(BASE + "/LICENSE", cache / "LICENSE")
    fetch(BASE + "/Programs/modules/maps_green/ord.sfz", cache / "ord.sfz")
    assert "CC0 1.0 Universal" in (cache / "LICENSE").read_text()
    assets = {}
    for region in (cache / "ord.sfz").read_text().split("<region>"):
        m = re.search(r"pitch_keycenter=(\d+)", region)
        n = re.search(
            r"sample=\.\./(Samples/green/ord/twang_[a-g][b#s]?\d_(?:mf|f|p)_rr\d\.wav)",
            region,
        )
        if m and n and int(m[1]) in PITCHES:
            assets.setdefault(int(m[1]), set()).add(n[1])
    rng = np.random.default_rng(675817)
    rows, seen = [], set()
    for _ in range(4000):
        ps = tuple(
            sorted(
                rng.choice(
                    sorted(assets), int(rng.integers(2, 7)), replace=False
                ).tolist()
            )
        )
        if ps in seen:
            continue
        try:
            solve_playable([QuantizedNote(0, 2, p, 1) for p in ps])
        except UnplayableTabError:
            continue
        seen.add(ps)
        rows.append(
            {
                "id": str(len(rows)),
                "truth": list(ps),
                "sources": {str(p): str(rng.choice(sorted(assets[p]))) for p in ps},
            }
        )
        if len(rows) == 24:
            break
    assert len(rows) == 24

    def download(name):
        assert re.fullmatch(
            r"Samples/green/ord/twang_[a-g][b#s]?\d_(?:mf|f|p)_rr\d\.wav", name
        )
        fetch(BASE + "/" + name, cache / name)
        return name, hashlib.sha256((cache / name).read_bytes()).hexdigest()

    with ThreadPoolExecutor(max_workers=6) as ex:
        hashes = dict(
            ex.map(download, sorted({n for v in rows for n in v["sources"].values()}))
        )
    for i, r in enumerate(rows):
        stems = {
            p: clip(
                cache / r["sources"][str(p)],
                0.2 + (j * 0.04 if i % 3 == 0 else 0),
                float(rng.uniform(0.7, 1.2))
                * (0.16 if i % 4 == 0 and j == len(r["truth"]) - 1 else 1),
            )
            for j, p in enumerate(r["truth"])
        }
        y = sum(stems.values())
        scale = 0.86 / max(abs(y))
        sf.write(out / f"{r['id']}.wav", y * scale, SR, subtype="FLOAT")
    report = {"rows": rows, "sha256": hashes, "source": BASE, "license": "CC0-1.0"}
    (out / "manifest.json").write_text(json.dumps(report, indent=2))
    return report


def harmonic_parent(p, pitches):
    # Assume standard tuning (E2 minimum), linear integer harmonics, not subharmonics,
    # intermodulation, noise or other instruments.
    return any(
        40 <= q < p
        and (h := 2 ** ((p - q) / 12)) >= 1.975
        and abs(h - round(h)) < 0.025
        for q in pitches
    )


def choices(b, s):
    b, s = set(b), set(s)
    union = b | s
    common = b & s
    return {
        "bp": sorted(b),
        "sound": sorted(s),
        "union": sorted(union),
        "intersection": sorted(common),
        # A minimum note-range guard does not establish that the candidate is real.
        "guarded_common": sorted(common | {p for p in b if p < 52}),
        "guarded_sound": sorted(s | {p for p in b if p < 52}),
        # Symmetric veto only if both detectors agree on a possible lower parent.
        "parent_veto": sorted(
            common | {p for p in union - common if not harmonic_parent(p, common)}
        ),
        # Report ambiguous disagreements as review candidates, not forcibly deleted notes.
        "uncertain": sorted(p for p in union - common if harmonic_parent(p, common)),
    }


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--root", type=Path, required=True)
    a.add_argument("--exe", type=Path, required=True)
    o = a.parse_args()
    r = o.root
    out = r / "physical-new"
    out.mkdir(exist_ok=True)
    manifest = (
        fixtures(r, out)
        if not (out / "manifest.json").exists()
        else json.loads((out / "manifest.json").read_text())
    )
    rows = []
    for v in manifest["rows"]:
        f = out / f"{v['id']}.wav"
        y, sr = sf.read(f)
        b = sorted({int(e.midi) for e in detect_events_poly(f) if e.midi in PITCHES})
        s = sorted(
            {p for typ, p, t in infer(o.exe, y, sr, []) if typ == 0 and p in PITCHES}
        )
        rows.append(dict(**v, **choices(b, s)))
        print(
            v["id"],
            v["truth"],
            rows[-1]["guarded_common"],
            rows[-1]["parent_veto"],
            flush=True,
        )
    report = {
        "manifest": manifest,
        "metrics": {
            k: metric([{"truth": v["truth"], "pred": v[k]} for v in rows])
            for k in choices([], [])
            if k != "uncertain"
        },
        "rows": rows,
    }
    (out / "results.json").write_text(json.dumps(report, indent=2))
    print(report["metrics"], flush=True)


if __name__ == "__main__":
    main()
