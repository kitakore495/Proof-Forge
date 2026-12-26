import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from experiments.cross_contracts import cases, ROOT
from proof_forge.crosscheck import classify, compare, export_b
from proof_forge.core import Check, verify
from proof_forge.frontend import parse
from proof_forge.symbolic import build, read_spec

DATA = {name: (parse(src), a, b) for name, src, a, b in cases()}


class CrossCheckTests(unittest.TestCase):
    def test_orientation(self):
        fn, a, b = DATA["batches"]
        for left, right, win in ((a, b, "A"), (b, a, "B")):
            data = compare(fn, left, right, mode="lift")
            self.assertEqual(data["status"], "HINT_GAP")
            for row, cols in data["matrix"].items():
                for cell in cols.values():
                    self.assertEqual(cell["verdict"], "PROVED" if row == win else "UNKNOWN")
                    self.assertEqual(len(cell["checks"]), 5)

    def test_auto_cannot_read_reference_hint(self):
        fn, a, b = DATA["transfer"]
        self.assertEqual(compare(fn, a, b)["status"], "NEITHER_PROVES")
        self.assertEqual(compare(fn, a, b, mode="supplied")["status"], "BOTH_TRANSFER")

    def test_reference_proofs(self):
        for name, args in DATA.items():
            with self.subTest(name=name):
                self.assertEqual(compare(*args, mode="supplied")["status"], "BOTH_TRANSFER")

    def test_mismatch_on_unreturned_values(self):
        fn, a, b = DATA["batches"]
        weak = b.replace(" and 3 * (result - 1) < old_n", "")
        with patch("proof_forge.crosscheck.infer") as search:
            data = compare(fn, a, weak)
            search.assert_not_called()
        self.assertEqual(data["status"], "GOAL_DIFFERENCE")
        self.assertFalse(data["matrix"])
        vals = data["gate"]["goal_xor"]["assignment"]
        self.assertGreater(vals["result"], (vals["old_n"] + 2) // 3)

    def test_domain_mismatch_and_empty(self):
        fn, a, b = DATA["batches"]
        self.assertEqual(compare(fn, a, b.replace(">= 0", "> 0"))["status"], "DOMAIN_DIFFERENCE")
        empty = a.replace("old_n >= 0", "0 == 1")
        self.assertEqual(compare(fn, empty, empty)["status"], "EMPTY_DOMAIN")

    def test_ignore_difference_outside_domain(self):
        fn, a, b = DATA["batches"]
        changed = b.replace('ensures = "', 'ensures = "old_n < 0 or ')
        self.assertEqual(compare(fn, a, changed, mode="supplied")["status"], "BOTH_TRANSFER")

    def test_inconclusive_gate(self):
        with patch("proof_forge.crosscheck.query", return_value=Check("timeout")):
            self.assertEqual(compare(*DATA["interval"])["status"], "GATE_INCONCLUSIVE")

    def test_cell_timeout_and_conflict(self):
        matrix = compare(*DATA["interval"], mode="supplied")["matrix"]
        cell = matrix["A"]["B"]
        cell["checks"]["exit"] = "timeout"
        self.assertEqual(classify(matrix), "CHECK_INCONCLUSIVE")
        cell["checks"]["exit"] = "sat"
        self.assertEqual(classify(matrix), "CONFLICT")
        cell.update(domain="unknown", checks={})
        self.assertEqual(classify(matrix), "CHECK_INCONCLUSIVE")

    def test_recheck_before_export(self):
        fn, a, b = DATA["batches"]
        data = compare(fn, a, b, mode="lift")
        data["hints"]["A"]["rank"] = "0"
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "out.toml"
            with self.assertRaises(ValueError):
                export_b(fn, data, target)
            self.assertFalse(target.exists())

    def test_cli_transfer(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "proof.toml"
            report = Path(folder) / "report.json"
            cmd = [sys.executable, "-m", "proof_forge", "compare", ROOT / "batches.py",
                   ROOT / "batches.toml", ROOT / "batches_bounds.toml",
                   "--mode", "lift", "--save-b", out, "--json", report]
            process = subprocess.run(cmd, capture_output=True, encoding="utf-8")
            self.assertEqual(process.returncode, 0, process.stderr + process.stdout)
            proof = out.read_text(encoding="utf-8")
            data = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual(data["contracts"]["B"], read_spec(proof, True)["contract"])
            self.assertEqual(verify(build(DATA["batches"][0], proof)).verdict, "PROVED")
            self.assertEqual(subprocess.run(cmd[:-2], capture_output=True).returncode, 2)
