import json
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from experiments.repair_routes import cases, EXAMPLES
from proof_forge.core import verify
from proof_forge.frontend import parse
from proof_forge.repair import repair
from proof_forge.symbolic import build

DATA = {name: (parse(src), spec) for name, src, spec in cases()}


class RepairTests(unittest.TestCase):
    def test_rank_witness(self):
        result, log = repair(*DATA["flat"])
        self.assertEqual(log["probe"]["status"], "RANK_WITNESS")
        self.assertEqual(log["probe"]["rank_before"], 0)
        self.assertEqual(log["probe"]["rank_after"], 0)
        self.assertEqual(log["rounds"][0]["action"], "rank")
        self.assertEqual(result.report.verdict, "PROVED")

    def test_constant_flag(self):
        result, log = repair(*DATA["missing_fact"])
        self.assertEqual(log["probe"]["status"], "NO_WITNESS_WITHIN_BOUND")
        self.assertEqual(result.rank, "n")
        self.assertIn("enabled >= 1", result.invariant)
        self.assertEqual(result.report.verdict, "PROVED")
        self.assertEqual(repair(*DATA["missing_fact"], strategy="rank")[0].report.verdict,
                         "UNKNOWN")

    def test_two_repairs(self):
        self.assertEqual(repair(*DATA["both"], rounds=1)[0].report.verdict, "UNKNOWN")
        result, log = repair(*DATA["both"], rounds=2)
        self.assertEqual([x["action"] for x in log["rounds"]], ["rank", "both"])
        self.assertEqual(result.report.verdict, "PROVED")

    def test_unconditional_joint_baseline(self):
        result, log = repair(*DATA["both"], strategy="both", rounds=1)
        self.assertIsNone(log["probe"])
        self.assertEqual(result.report.verdict, "PROVED")

    def test_matched_second_round(self):
        for strategy in ("rank-first", "facts-first"):
            result, log = repair(*DATA["both"], strategy=strategy)
            self.assertEqual(log["rounds"][1]["action"], "both")
            self.assertEqual(result.report.verdict, "PROVED")

    def test_stuck_does_not_prove_or_disprove(self):
        result, log = repair(*DATA["stalled"])
        self.assertEqual(log["probe"]["status"], "RANK_WITNESS")
        self.assertEqual(result.report.verdict, "UNKNOWN")
        self.assertTrue(result.report.partial)

    def test_no_hit_is_not_evidence_of_unreachability(self):
        short, log = repair(*DATA["delayed"], steps=2, rounds=1)
        self.assertEqual(log["probe"]["status"], "NO_WITNESS_WITHIN_BOUND")
        self.assertEqual(short.report.verdict, "UNKNOWN")
        good, log = repair(*DATA["delayed"], steps=3, rounds=1)
        self.assertEqual(log["probe"]["step"], 3)
        self.assertEqual(good.report.verdict, "PROVED")

    def test_lower_bound(self):
        result, log = repair(*DATA["ascending"])
        self.assertLess(log["probe"]["rank_before"], 0)
        self.assertEqual(result.report.verdict, "PROVED")

    def test_recheck_contract(self):
        for fn, text in DATA.values():
            result, _ = repair(fn, text)
            self.assertEqual(tomllib.loads(text)["contract"], tomllib.loads(result.text)["contract"])
            self.assertEqual(verify(build(fn, result.text)).verdict, result.report.verdict)

    def test_cutoff(self):
        with patch("proof_forge.repair.monotonic", side_effect=[0, 10]):
            result, log = repair(*DATA["flat"])
        self.assertEqual(log["stop"], "INCONCLUSIVE")
        self.assertEqual(result.report.verdict, "UNKNOWN")

    def test_skip(self):
        fn, text = DATA["flat"]
        for changed in [text.replace("old_n >= 1", "0 == 1"),
                        text.replace('rank = "0"', 'rank = "n"'),
                        text.replace("total + n == old_n", "total >= 0")]:
            _, log = repair(fn, changed)
            self.assertEqual(log["rounds"], [])
            self.assertIsNone(log["probe"])

    def test_replay_disagreement(self):
        with patch("proof_forge.repair.run", return_value=0), self.assertRaises(ValueError):
            repair(*DATA["flat"])

    def test_cli(self):
        with tempfile.TemporaryDirectory() as directory:
            proof = Path(directory) / "result.toml"
            report = Path(directory) / "report.json"
            cmd = [sys.executable, "-m", "proof_forge", "verify", EXAMPLES / "guarded.py",
                   "--repair", "guided", "--save-proof", proof, "--feedback", report]
            p = subprocess.run(cmd, capture_output=True, encoding="utf-8")
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertEqual(json.loads(report.read_text(encoding="utf-8"))["repair"]["stop"],
                             "RECHECKED")
            self.assertTrue(proof.exists())
