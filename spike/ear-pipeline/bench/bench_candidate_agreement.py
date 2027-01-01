"""Fixed candidate agreement analysis; candidate union is not a final transcription."""

import argparse
import json
from pathlib import Path

from bench_blind_chords import metric


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    p = parser.parse_args().root
    s = json.loads((p / "soundshed-audit/results.json").read_text())
    d = json.loads((p / "direct-new/results.json").read_text())
    report = {}
    for ds, filename, key, section in [
        ("real-sample-chords", "recorded-results.json", "pred", "bp_raw"),
        ("freepats-chords", "third-results.json", "bp_raw", None),
        ("temporal-new", "results.json", "bp", None),
        ("live-chords", "live-results.json", "bp_raw", None),
        ("direct-new", "results.json", "bp", None),
    ]:
        old = d if ds == "direct-new" else json.loads((p / ds / filename).read_text())
        if section:
            old = old[section]
        a = {str(r["id"]): r for r in old["rows"]}
        rows = []
        for v in s[ds]["default"]["rows"]:
            b = set(a[str(v["id"])][key])
            ss = set(v["pred"])
            t = v["truth"]
            rows.append(
                {
                    "id": v["id"],
                    "truth": t,
                    "bp": sorted(b),
                    "sound": sorted(ss),
                    "union": sorted(b | ss),
                    "intersection": sorted(b & ss),
                    "disagreement": sorted(b ^ ss),
                }
            )
        m = {
            k: metric([{"truth": r["truth"], "pred": r[k]} for r in rows])
            for k in ["bp", "sound", "union", "intersection"]
        }
        report[ds] = {"metrics": m, "rows": rows}
        print(ds, m)
    (p / "soundshed-audit/ensemble-results.json").write_text(
        json.dumps(report, indent=2)
    )


if __name__ == "__main__":
    main()
