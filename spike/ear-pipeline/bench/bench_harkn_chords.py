"""Run audited Harkn Orchestra locally on our own diagnostic chord WAVs.
Requires model source and verified MIT weights already available; no network inference.
"""

import argparse
import json
import socket
import sys
import time
from pathlib import Path

from bench_blind_chords import metric


def deny_network(*args, **kwargs):
    raise RuntimeError("network disabled during inference")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model-dir", required=True, type=Path)
    ap.add_argument("--case-dir", required=True, type=Path)
    ap.add_argument("--output", required=True, type=Path)
    ap.add_argument(
        "--suite", choices=["blind", "fusion", "transfer", "recorded"], default="blind"
    )
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    sys.path.insert(0, str(args.model_dir.resolve()))
    import transcribe as harkn

    socket.socket.connect = deny_network
    socket.create_connection = deny_network
    socket.getaddrinfo = deny_network
    model = harkn.load_model(args.model_dir / "model.safetensors", False)
    stats = json.loads((args.model_dir / "spectrogram_stats.json").read_text())
    starts = [64, 59, 55, 50, 45, 40]
    if args.suite == "blind":
        ref = json.loads((args.case_dir / "blind-results.json").read_text())["holdout"][
            "rows"
        ]
    elif args.suite == "fusion":
        ref = json.loads((args.case_dir / "fusion-results.json").read_text())["rows"]
    elif args.suite == "recorded":
        ref = json.loads((args.case_dir / "manifest.json").read_text())["rows"]
    else:
        ref = json.loads((args.case_dir / "transfer-results.json").read_text())["rows"]
    rows = []
    for v in ref[: args.limit or None]:
        i = v["id"]
        fname = f"test-{i}.wav" if args.suite == "fusion" else f"{i}.wav"
        start = time.monotonic()
        out = harkn.transcribe(str(args.case_dir / fname), model, stats)
        notes = out["notes"]
        pitches = [
            starts[n["string"] - 1] + n["fret"]
            for n in notes
            if n["fret"] is not None and 1 <= n["string"] <= 6
        ]
        row = {
            "id": i,
            "truth": v["truth"],
            "pred": sorted(set(pitches)),
            "notes": notes,
            "elapsed": round(time.monotonic() - start, 2),
        }
        rows.append(row)
        print(i, row["truth"], row["pred"], len(notes), row["elapsed"], flush=True)
        args.output.write_text(
            json.dumps({"metrics": metric(rows), "rows": rows}, indent=2)
        )
    print("HARKN", metric(rows), flush=True)


if __name__ == "__main__":
    main()
