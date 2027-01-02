"""Offline commercial-candidate artifact gate (research-only, not a model loader)."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from types import MappingProxyType
from typing import Mapping


@dataclass(frozen=True)
class Artifact:
    license: str
    sha256: str | None
    approved_local_candidate: bool
    source: str
    reason: str


# This catalog is review-controlled code, not supplied by model download metadata
# or the CLI user. Approval applies only to local candidate evaluation, not release.
CATALOG = MappingProxyType({
    "tsumugi-guitar-v1.5": Artifact(
        "MIT",
        "59c8335517d1faf7d735fef29e061181d87b96385f2e9a08332791e2b64affd4",
        True,
        "https://huggingface.co/anime-song/instrument_agnostic_amt",
        "Core weight license declared MIT; verify distribution rights separately.",
    ),
    "guitar-ml-v9-int8": Artifact(
        "MIT-declared",
        "6f3bb1bc41a6bd454aa0938335a053b96e265c7fe1a1135e4703ea28d30bc352",
        False,
        "https://github.com/mgechev/guitar-ml#license",
        "Maintainer declares MIT for released checkpoints; exact delivery "
        "artifact provenance remains pending.",
    ),
    "sheetsage2-refined": Artifact(
        "CC-BY-NC-4.0", None, False,
        "https://huggingface.co/anime-song/SheetSage2-Refined",
        "Optional Tsumugi component is noncommercial.",
    ),
    "music2note-v17": Artifact(
        "CC-BY-NC-SA-4.0", None, False,
        "https://github.com/codjjj/music2note",
        "Weights noncommercial despite MIT code.",
    ),
})


@dataclass(frozen=True)
class Decision:
    artifact_id: str
    allowed: bool
    reason: str


def check_artifact(
    artifact_id: str,
    path: Path | None,
    *,
    catalog: Mapping[str, Artifact] = CATALOG,
) -> Decision:
    def deny(reason: str) -> Decision:
        return Decision(artifact_id, False, reason)

    artifact = catalog.get(artifact_id)
    if artifact is None:
        return deny("unknown-artifact")
    if artifact.license not in {"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause"}:
        return deny("license-not-approved")
    if not artifact.approved_local_candidate:
        return deny("review-pending")
    expected = artifact.sha256
    if not expected or len(expected) != 64 or any(c not in "0123456789abcdef" for c in expected):
        return deny("missing-or-invalid-pin")
    if path is None:
        return deny("missing-local-artifact")
    try:
        if not path.is_file() or path.is_symlink():
            return deny("missing-or-nonregular-local-artifact")
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError:
        return deny("unreadable-local-artifact")
    if digest.hexdigest() != expected:
        return deny("sha256-mismatch")
    return Decision(artifact_id, True, "verified-local-candidate")


def select_candidate(
    primary: tuple[str, Path | None],
    fallback: tuple[str, Path | None] | None = None,
    *,
    catalog: Mapping[str, Artifact] = CATALOG,
) -> tuple[Decision, ...]:
    """Return every attempted decision; never discover/download a fallback."""
    initial = check_artifact(*primary, catalog=catalog)
    if initial.allowed or fallback is None:
        return (initial,)
    return initial, check_artifact(*fallback, catalog=catalog)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact_id")
    parser.add_argument("file", type=Path, nargs="?")
    args = parser.parse_args()
    decision = check_artifact(args.artifact_id, args.file)
    print(json.dumps(decision.__dict__, sort_keys=True))
    return 0 if decision.allowed else 2


if __name__ == "__main__":
    raise SystemExit(main())
