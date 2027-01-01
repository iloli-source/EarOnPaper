"""Re-fetch exact official CC0 public previews by saved URLs and verify hashes.
Only isolated chord sounds, no songs and no login-gated originals.
"""

import argparse
import hashlib
import json
import urllib.request
from pathlib import Path


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--manifest", required=True, type=Path)
    p.add_argument("--source-dir", required=True, type=Path)
    a = p.parse_args()
    rows = json.loads(a.manifest.read_text())
    a.source_dir.mkdir(exist_ok=True, parents=True)
    for row in rows:
        if (
            row["license"] != "CC0-1.0"
            or not row["public_preview"].startswith(
                "https://cdn.freesound.org/previews/"
            )
            or not row["source"].startswith(
                "https://freesound.org/people/SpeedY/sounds/"
            )
        ):
            raise ValueError("unexpected source or license")
        f = a.source_dir / f"{int(row['id'])}.mp3"
        if not f.exists():
            with urllib.request.urlopen(row["public_preview"], timeout=45) as r:
                b = r.read(10_000_000)
            if hashlib.sha256(b).hexdigest() != row["sha256"]:
                raise ValueError("public preview changed")
            f.write_bytes(b)
        if hashlib.sha256(f.read_bytes()).hexdigest() != row["sha256"]:
            raise ValueError("cached preview does not match")
    (a.source_dir / "manifest.json").write_text(json.dumps(rows, indent=2))


if __name__ == "__main__":
    main()
