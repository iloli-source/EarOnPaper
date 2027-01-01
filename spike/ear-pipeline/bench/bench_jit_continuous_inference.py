import json
import sys
from pathlib import Path

import numpy as np
import torch
from jit_mpe import load
from jit_mpe.infer import estimate, read_audio

torch.set_num_threads(1)
torch.set_num_interop_threads(1)
model = load("S", 1)
root = Path(sys.argv[1])
out = Path(sys.argv[2])
res = {}
for p in sorted((root / "blind").glob("*.wav")):
    t, hz = estimate(read_audio(p), model)
    m = np.full(hz.shape, -1, dtype=int)
    k = hz > 0
    m[k] = np.rint(69 + 12 * np.log2(hz[k] / 440)).astype(int)
    events = []
    for pitch in range(21, 109):
        a = np.any(m == pitch, axis=1)
        idx = np.flatnonzero(np.diff(np.r_[0, a, 0].astype(int)))
        for s, e in zip(idx[::2], idx[1::2]):
            if e - s >= 5 and t[s] < 40:
                events.append(
                    [int(pitch), float(t[s]), min(40, float(t[e - 1] + 0.01))]
                )
    res[p.stem] = events
    out.write_text(json.dumps(res))
    print(p.stem, len(events), flush=True)
