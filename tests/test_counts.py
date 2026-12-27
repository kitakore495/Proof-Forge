import itertools
import unittest
from unittest.mock import patch

from experiments.count_suite import cases
from proof_forge.check_cli import bounded, explain
from proof_forge.first_match import analyze

SIGN, MOD, WEIGHT = cases()


class CountTests(unittest.TestCase):
    def test_proofs(self):
        for t in cases():
            report = analyze(t.source, t.spec, 0)
            self.assertEqual(report["status"], "PROVED")
            self.assertEqual(report["checks"], dict.fromkeys(("init", "preserve", "exhausted"), "unsat"))
            self.assertTrue(report["termination"])
            self.assertEqual(t.spec, report["proof"])
            self.assertTrue(report["relations"])
        self.assertIn("cost - @one - @two == 0", analyze(MOD.source, MOD.spec, 0)["relations"])

    def test_cli(self):
        r = bounded(dict(source=SIGN.source, spec=SIGN.spec, deepseek=False, candidates=None,
                         budget_ms=15000, bound=0))
        self.assertEqual(r["status"], "PROVED")
        self.assertIn("组合", str(explain(r)))

    def test_concrete(self):
        # Independently compare the frozen Python implementations with direct definitions.
        implementations = []
        for t in cases():
            scope = {}
            exec(t.source, scope)
            implementations.append(next(v for k, v in scope.items() if not k.startswith("_")))
        sign, cost, points = implementations
        for n in range(5):
            for xs in itertools.product(range(-2, 3), repeat=n):
                self.assertEqual(sign(xs), max(sum(x > 0 for x in xs), sum(x < 0 for x in xs)))
                self.assertEqual(cost(xs), sum(x % 3 == 1 for x in xs) + sum(x % 3 == 2 for x in xs))
                self.assertEqual(points(xs, 0, 1), 2*sum(x >= 0 for x in xs) - len(xs[1:]))

    def test_replay(self):
        for t, src in [(SIGN, SIGN.source.replace("max", "min")),
                       (MOD, MOD.source.replace("!= 0", "== 1")),
                       (WEIGHT, WEIGHT.source.replace("if i", "elif i"))]:
            r = analyze(src, t.spec, 3)
            self.assertEqual(r["status"], "DISPROVED")
            self.assertNotEqual(r["evidence"]["expected"], r["evidence"]["actual"])
            if t == WEIGHT:
                xs, threshold, start = r["evidence"]["inputs"]
                self.assertEqual(r["evidence"]["expected"],
                                 2*sum(x >= threshold for x in xs) - sum(i >= start for i in range(len(xs))))

    def test_failed_replay(self):
        with patch("proof_forge.first_match._native", side_effect=ValueError):
            r = analyze(SIGN.source.replace("max", "min"), SIGN.spec, 2)
            self.assertEqual(r["status"], "CHECK_ERROR")

    def test_nested_three(self):
        src = SIGN.source.replace("max(pos, neg)", "min(max(pos, neg), pos + neg)")
        spec = SIGN.spec.replace("negative =", 'nonzero = "value != 0", negative =')
        spec = spec.replace("max(positive, negative)", "min(max(positive, negative), nonzero)")
        self.assertEqual(analyze(src, spec, 0)["status"], "PROVED")

    def test_reject_shadowing_and_invalid(self):
        for src in [SIGN.source.replace("larger", "max"), SIGN.source.replace("nums):", "nums, min):"),
                    SIGN.source.replace("pos =", "max ="), SIGN.source.replace("max(", "evil(")]:
            with self.assertRaises(ValueError):
                analyze(src, SIGN.spec, 1)
        for expr in ["max(one)", "one * two", "one // 0", "one + absent", "len(one)", "one or two"]:
            with self.assertRaises(ValueError):
                analyze(MOD.source, MOD.spec.replace("one + two", expr), 1)
        for spec in [MOD.spec + "other = 1", MOD.spec.replace("one =", "min ="),
                     MOD.spec.replace("one =", "while ="), MOD.spec + "min_length = true"]:
            with self.assertRaises(ValueError):
                analyze(MOD.source, spec, 1)

    def test_unknown_not_counterexample(self):
        r = analyze(SIGN.source.replace("max", "min"), SIGN.spec + "min_length = 2", 1)
        self.assertEqual(r["status"], "UNKNOWN")
        self.assertNotIn("evidence", r)
