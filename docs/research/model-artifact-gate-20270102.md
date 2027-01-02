# Offline artifact eligibility preflight (#158), 2027-01-02

This research-only check allows only review-controlled local candidate identities,
a permissive declared weight license, an explicit local-evaluation approval,
and an exact SHA-256 pin. It does not load models, download fallback assets,
change the default transcription engine, or establish legal clearance.

- Tsumugi guitar v1.5 core: declared MIT; pinned to the checkpoint used previously.
- Optional SheetSage2-Refined and Music2Note V17 weights: noncommercial; denied.
- guitar-ml v9 INT8: maintainer states released checkpoints MIT; exact artifact
  provenance still requires review; denied pending that review.
- Unknown, missing, nonregular, unpinned, tampered, or unapproved weights fail.
  An explicitly supplied fallback must independently pass the same gate.

Run from `spike/ear-pipeline/bench`:

```sh
python -m unittest -v test_model_artifact_gate
python model_artifact_gate.py tsumugi-guitar-v1.5 /path/to/pinned/checkpoint
```

12 stdlib tests passed, including CLI exit 2 for noncommercial weights.
Positive test uses a synthetic file with a test-controlled pin, not the
real checkpoint. The real catalog refuses a wrong checkpoint hash.
Actual checkpoint availability could not be verified in this run.
No model inference or product changes were made.

Remaining before integration: enumerate *every* runtime-loaded component,
verify the actual immutable bytes used by the loader (preflight path check
alone is not race-free), disable implicit downloads, test offline failure
and fallback through the actual engine entry point, and separately confirm
commercial distribution and training provenance. #158 remains open.
