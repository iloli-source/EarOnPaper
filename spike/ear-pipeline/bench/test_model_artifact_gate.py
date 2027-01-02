from dataclasses import replace
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from model_artifact_gate import Artifact, CATALOG, check_artifact, select_candidate


class ArtifactGateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "fake.bin"
        self.path.write_bytes(b"test fixture, no model")
        self.record = Artifact(
            "MIT", hashlib.sha256(self.path.read_bytes()).hexdigest(), True,
            "test-fixture", "not a real model",
        )
        self.catalog = {"fixture": self.record}

    def check(self, artifact="fixture", path=None):
        return check_artifact(artifact, self.path if path is None else path,
                              catalog=self.catalog)

    def test_pinned_approved(self):
        self.assertTrue(self.check().allowed)

    def test_unknown(self):
        self.assertEqual(self.check("unknown").reason, "unknown-artifact")

    def test_missing(self):
        self.assertEqual(self.check(path=self.path.with_name("missing")).reason,
                         "missing-or-nonregular-local-artifact")

    def test_hash_mismatch(self):
        self.path.write_bytes(b"changed")
        self.assertEqual(self.check().reason, "sha256-mismatch")

    def test_noncommercial_license(self):
        self.catalog["fixture"] = replace(self.record, license="CC-BY-NC-SA-4.0")
        self.assertEqual(self.check().reason, "license-not-approved")

    def test_pending_review(self):
        self.catalog["fixture"] = replace(self.record, approved_local_candidate=False)
        self.assertEqual(self.check().reason, "review-pending")

    def test_no_pin(self):
        self.catalog["fixture"] = replace(self.record, sha256=None)
        self.assertEqual(self.check().reason, "missing-or-invalid-pin")

    def test_real_catalog_denies_nc_even_if_file_exists(self):
        for name in ("sheetsage2-refined", "music2note-v17", "guitar-ml-v9-int8"):
            with self.subTest(name=name):
                self.assertFalse(check_artifact(name, self.path).allowed)

    def test_real_catalog_does_not_allow_dummy_core_weight(self):
        self.assertTrue(CATALOG["tsumugi-guitar-v1.5"].approved_local_candidate)
        self.assertEqual(check_artifact("tsumugi-guitar-v1.5", self.path).reason,
                         "sha256-mismatch")

    def test_fallback_also_gated(self):
        missing = ("fixture", self.path.with_name("missing"))
        nc = ("unknown", self.path)
        self.assertFalse(select_candidate(missing, nc, catalog=self.catalog)[-1].allowed)
        self.assertTrue(select_candidate(missing, ("fixture", self.path),
                                         catalog=self.catalog)[-1].allowed)

    def test_no_automatic_fallback(self):
        self.assertEqual(len(select_candidate(("fixture", None),
                                              catalog=self.catalog)), 1)

    def test_cli_exit_nonzero(self):
        result = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("model_artifact_gate.py")),
             "sheetsage2-refined", str(self.path)], capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("license-not-approved", result.stdout)


if __name__ == "__main__":
    unittest.main()
