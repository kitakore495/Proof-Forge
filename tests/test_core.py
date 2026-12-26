import subprocess
import sys
import unittest
from dataclasses import replace
from unittest.mock import Mock, patch

import z3

from proof_forge.core import Check, Loop, verify
from proof_forge.tournament import tournament


class VerificationTests(unittest.TestCase):
    def setUp(self):
        self.loop = tournament()

    def test_tournament_all_positive_inputs(self):
        report = verify(self.loop)
        self.assertEqual(report.verdict, "PROVED")
        self.assertEqual(len(report.checks), 5)
        self.assertTrue(report.partial and report.termination)

    def test_weak_invariant_only_loses_exit(self):
        report = verify(tournament("weak"))
        self.assertEqual(report.verdict, "UNKNOWN")
        self.assertTrue(report.termination)
        self.assertFalse(report.partial)
        self.assertEqual(report.checks["exit"].status, "sat")
        self.assertIn("N=", report.checks["exit"].detail)

    def test_constant_rank(self):
        report = verify(tournament("flat"))
        self.assertTrue(report.partial)
        self.assertFalse(report.termination)
        self.assertEqual(report.checks["decrease"].status, "sat")

    def test_empty_input_domain(self):
        report = verify(tournament("empty"))
        self.assertEqual(report.verdict, "INVALID_SPEC")
        self.assertFalse(report.checks)
        self.assertFalse(report.partial or report.termination)

    def test_invalid_initial_invariant_invalidates_both_claims(self):
        report = verify(replace(self.loop, invariant=z3.BoolVal(False)))
        self.assertEqual(report.checks["init"].status, "sat")
        self.assertFalse(report.partial or report.termination)

    def test_dropped_bye_breaks_preservation(self):
        n, t = self.loop.state
        report = verify(replace(self.loop, step=(n / 2, t + n / 2)))
        self.assertEqual(report.checks["preserve"].status, "sat")
        self.assertFalse(report.partial or report.termination)
        self.assertEqual(report.verdict, "UNKNOWN")

    def test_unbounded_decrease_is_not_a_termination_proof(self):
        x = z3.Int("x")
        yes = z3.BoolVal(True)
        loop = Loop((), (x,), yes, (z3.IntVal(0),), yes, (x - 1,), yes, yes, x)
        report = verify(loop)
        self.assertEqual(report.checks["lower_bound"].status, "sat")
        self.assertEqual(report.checks["decrease"].status, "unsat")
        self.assertFalse(report.termination)

    def test_other_loop_counts_batches_of_three(self):
        size, left, count = z3.Ints("size left count")
        loop = Loop(inputs=(size,), state=(left, count), pre=size >= 0,
                    init=(size, z3.IntVal(0)), guard=left >= 3,
                    step=(left - 3, count + 1), post=count == size / 3,
                    invariant=z3.And(left >= 0, left + count * 3 == size), rank=left)
        self.assertEqual(verify(loop).verdict, "PROVED")

    def test_invalid_models_rejected(self):
        n, t = self.loop.state
        for change in [dict(pre=n > 0), dict(init=(n, t)), dict(state=(n, n)),
                       dict(rank=z3.Real("q")), dict(step=(n,)), dict(post=z3.Int("y") > 0)]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify(replace(self.loop, **change))

    def test_timeout_and_other_unknown_are_distinct(self):
        for reason, expected in [("timeout", "timeout"), ("incomplete", "unknown")]:
            solver = Mock()
            solver.check.return_value = z3.unknown
            solver.reason_unknown.return_value = reason
            with patch("proof_forge.core.z3.Solver", return_value=solver):
                report = verify(self.loop, 17)
                self.assertEqual(report.verdict, "UNKNOWN")
                self.assertEqual(report.domain.status, expected)
                self.assertFalse(report.checks)
                solver.set.assert_called_with(timeout=17)

    def test_timeout_on_decrease_preserves_partial_result(self):
        answers = iter([Check("sat")] + [Check("unsat")] * 4 + [Check("timeout")])
        report = verify(self.loop, solve=lambda *_: next(answers))
        self.assertEqual(report.verdict, "UNKNOWN")
        self.assertTrue(report.partial)
        self.assertFalse(report.termination)

    def test_budget(self):
        with self.assertRaises(ValueError):
            verify(self.loop, 0)

    def test_cli_utf8_and_exit_codes(self):
        for case, code, verdict in [("correct", 0, "PROVED"), ("weak", 1, "UNKNOWN"),
                                    ("flat", 1, "UNKNOWN"), ("empty", 2, "INVALID_SPEC")]:
            result = subprocess.run([sys.executable, "-m", "proof_forge", "--case", case,
                                     "--verbose"], capture_output=True, encoding="utf-8")
            self.assertEqual(result.returncode, code, result.stderr)
            self.assertIn("结论： " + verdict, result.stdout)
            if case != "empty":
                self.assertEqual(result.stdout.count("待证"), 5)
