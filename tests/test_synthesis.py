import json
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from proof_forge.core import verify
from proof_forge.frontend import parse
from proof_forge.symbolic import build
from proof_forge.synthesis import infer, offline

ROOT = Path(__file__).resolve().parents[1] / "examples"


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


FN = parse(read("tournament.py"))
SPEC = read("tournament_contract.toml")
BATCH = parse(read("batches.py"))
OTHER = read("batches.toml")


class SynthesisTests(unittest.TestCase):
    def test_contract_only(self):
        result, log = infer(FN, SPEC)
        self.assertEqual(result.report.verdict, "PROVED")
        self.assertIn("n + total == old_n", result.invariant)
        self.assertIn("n >= 1", result.invariant)
        self.assertTrue(any("精简" in line for line in log))
        self.assertEqual(verify(build(FN, result.text)).verdict, "PROVED")

    def test_renaming(self):
        src = read("tournament.py").replace("total", "played")
        result, _ = infer(parse(src), SPEC)
        self.assertIn("played", result.invariant)
        self.assertEqual(result.report.verdict, "PROVED")

    def test_increasing_counter(self):
        src = "def f(n):\n    i = 0\n    while i < n:\n        i += 1\n    return i"
        result, _ = infer(parse(src), SPEC.replace("old_n - 1", "old_n"))
        self.assertEqual(result.rank, "n - i")
        self.assertEqual(result.report.verdict, "PROVED")

    def test_no_reference_proof_leak(self):
        result, _ = infer(BATCH, OTHER)
        self.assertTrue(result.report.termination)
        self.assertEqual(result.report.verdict, "UNKNOWN")
        self.assertNotIn("//", result.invariant)
        self.assertEqual(verify(build(BATCH, OTHER)).verdict, "PROVED")

    def test_inconsistent_pre(self):
        result, _ = infer(FN, SPEC.replace("old_n >= 1", "0 == 1"))
        self.assertEqual(result.report.verdict, "INVALID_SPEC")

    def test_cutoff_rechecks_unfiltered_candidates(self):
        with patch("proof_forge.synthesis.monotonic", side_effect=[0, 9]):
            result, log = infer(FN, SPEC)
        self.assertIn("timeout", str(log))
        self.assertEqual(result.report.verdict, "UNKNOWN")
        self.assertEqual(result.report.checks["init"].status, "sat")

    def test_offline_feedback(self):
        result, log = offline(BATCH, OTHER, read("batches_candidates.json"))
        self.assertIn("exit=sat", log[0])
        self.assertIn("decrease=sat", log[1])
        self.assertIn("PROVED", log[2])
        self.assertEqual(result.report.verdict, "PROVED")

    def test_no_combining_unrelated_attempts(self):
        candidates = json.loads(read("batches_candidates.json"))[:2]
        result, _ = offline(BATCH, OTHER, json.dumps(candidates))
        self.assertTrue(result.report.partial)
        self.assertFalse(result.report.termination)
        self.assertEqual(result.report.verdict, "UNKNOWN")

    def test_reject_changed_contract_and_calls(self):
        bad = [{"invariant": "0 == 0", "rank": "n", "requires": "0 == 1"},
               {"invariant": "abs(n) >= 0", "rank": "n"},
               {"invariant": "0 == 0", "rank": '0"\n[contract]\nrequires="0 == 1'}]
        with self.assertRaises(ValueError):
            offline(FN, SPEC, json.dumps(bad))
        ok = {"invariant": "n >= 1 and n + total == old_n", "rank": "n"}
        result, log = offline(FN, SPEC, json.dumps(bad + [ok]))
        self.assertEqual(sum("拒绝" in line for line in log), 3)
        self.assertEqual(tomllib.loads(result.text)["contract"], tomllib.loads(SPEC)["contract"])

    def test_cli_export_recheck_no_overwrite(self):
        def cli(*args):
            return subprocess.run([sys.executable, "-m", "proof_forge", "verify", *args],
                                  capture_output=True, encoding="utf-8")
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / "proof.toml"
            args = [ROOT / "tournament.py", "--auto", "--spec",
                    ROOT / "tournament_contract.toml", "--save-proof", out]
            self.assertEqual(cli(*args).returncode, 0)
            saved = out.read_bytes()
            self.assertEqual(cli(*args).returncode, 2)
            self.assertEqual(saved, out.read_bytes())
            self.assertEqual(cli(ROOT / "tournament.py", "--spec", out).returncode, 0)
            args[0] = ROOT / "tournament_bug.py"
            args[-1] = Path(directory) / "bug.toml"
            self.assertEqual(cli(*args).returncode, 3)
            self.assertFalse(args[-1].exists())
