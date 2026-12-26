import unittest
from pathlib import Path

import z3

from experiments.public_inv import ROOT
from proof_forge.affine import include, infer_rows, system_candidates
from proof_forge.core import verify
from proof_forge.frontend import parse
from proof_forge.invtrack import read_system, search
from proof_forge.repair import Budget, Stop
from proof_forge.symbolic import build
from proof_forge.synthesis import infer

EX = Path(__file__).resolve().parents[1] / "examples"
HALVE = parse((EX / "halve.py").read_text())
SPEC = (EX / "halve.toml").read_text()


class AffineTests(unittest.TestCase):
    def test_exact_arithmetic(self):
        k = 10**30 + 7
        self.assertEqual(include([(1, 0, 0), (0, 1, 0)], (k, 1)), [(1, -k, 0)])

    def test_halve_and_recheck(self):
        self.assertEqual(infer(HALVE, SPEC, balance=True)[0].report.verdict, "UNKNOWN")
        trial, _ = infer(HALVE, SPEC, affine=True)
        self.assertEqual(verify(build(HALVE, trial.text)).verdict, "PROVED")

    def test_wrong_goal(self):
        trial, _ = infer(HALVE, SPEC.replace("3 *", "4 *"), affine=True)
        self.assertEqual(trial.report.verdict, "UNKNOWN")

    def test_ex23_original_baseline_preserved(self):
        sys = read_system((ROOT / "ex23.sl").read_text())
        self.assertEqual(search(sys)["status"], "UNKNOWN")
        result = search(sys, affine=True)
        self.assertEqual(result["status"], "SAFE")
        self.assertIn("36 * y - z + c == 0", result["affine"])

    def test_unconstrained_next_state(self):
        x, nxt = z3.Ints("x next")
        self.assertEqual(infer_rows((x,), x == 1, (x,), z3.BoolVal(True),
                                    (nxt,), Budget(5000).check), [])

    def test_timeout_propagates(self):
        sys = read_system((ROOT / "ex23.sl").read_text())
        with self.assertRaises(Stop):
            system_candidates(sys, Budget(0).check)

    def test_empty_domain(self):
        result, _ = infer(HALVE, SPEC.replace("old_n >= 0", "old_n != old_n"), affine=True)
        self.assertEqual(result.report.verdict, "INVALID_SPEC")

    def test_sequential_updates(self):
        fn = parse("def f(n):\n    x = 1\n    while n > 0:\n        x += 2\n        n -= 1\n    return x\n")
        spec = SPEC.replace("3 * (old_n // 2)", "1 + 2 * old_n")
        trial, _ = infer(fn, spec, affine=True)
        self.assertEqual(trial.report.verdict, "PROVED")

    def test_no_rank_no_total_correctness(self):
        fn = parse("def f(n):\n    while n > 0:\n        n += 1\n    return n\n")
        trial, _ = infer(fn, SPEC.replace("3 * (old_n // 2)", "0"), affine=True)
        self.assertFalse(trial.report.termination)
        self.assertEqual(trial.report.verdict, "UNKNOWN")
