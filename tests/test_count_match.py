import itertools
import unittest
from unittest.mock import patch

from experiments.count_review import SPLIT, SPEC, cases
from experiments.representation_review import variants
from experiments.two_pass_review import HALF
from proof_forge.check_cli import bounded, explain
from proof_forge.first_match import analyze
from proof_forge.twopass import analyze as frequency


class CountTests(unittest.TestCase):
    def test_controls(self):
        for name, source, spec, correct in cases():
            with self.subTest(case=name):
                result = analyze(source, spec, 0 if correct else 4)
                if correct:
                    self.assertEqual("PROVED", result["status"])
                    self.assertTrue(result["termination"])
                    self.assertIn("@hits", explain(result))
                    self.assertEqual({"init", "preserve", "exhausted"}, set(result["checks"]))
                else:
                    self.assertEqual("DISPROVED", result["status"])
                    e = result["evidence"]
                    xs, = e["inputs"]
                    self.assertGreaterEqual(len(xs), 2)
                    self.assertEqual(len(xs), e["depth"])
                    self.assertEqual(sum(sum(xs[:i]) >= sum(xs[i:]) for i in range(1, len(xs))),
                                     e["expected"])
                    self.assertNotEqual(e["expected"], e["actual"])

    def test_exhaustive(self):
        for name, src, _, correct in cases():
            if correct and name != "other_predicate":
                scope = {}
                exec(src, scope)
                for n in range(2, 7):
                    for xs in itertools.product((-2, 0, 1), repeat=n):
                        expected = sum(sum(xs[:i]) >= sum(xs[i:]) for i in range(1, n))
                        self.assertEqual(expected, scope["waysToSplitArray"](list(xs)))

    def test_legal_bounds(self):
        bad = SPLIT.replace(">=", ">")
        info = analyze(bad, SPEC, 1)
        self.assertEqual("UNKNOWN", info["status"])
        self.assertIn("未搜索", explain(info))
        self.assertNotIn("evidence", info)
        with patch("proof_forge.first_match._native", return_value=1234):
            self.assertEqual("CHECK_ERROR", analyze(bad, SPEC, 2)["status"])

    def test_invalid(self):
        for src in [SPLIT.replace("n = len", "len = len"),
                    SPLIT.replace("len(nums)", "len([1])"),
                    SPLIT.replace("answer += 1", "return i"),
                    SPLIT.replace("right -= x", "nums[i] = x")]:
            with self.assertRaises(ValueError):
                analyze(src, SPEC, 3)
        for spec in [SPEC + "\n[first_match]", SPEC.replace("= 2", "= true"),
                     SPEC.replace("= 2", "= -1"), SPEC.replace("length and", "bad and")]:
            with self.assertRaises(ValueError):
                analyze(SPLIT, spec, 3)

    def test_worker(self):
        job = dict(source=SPLIT, spec=SPEC, bound=0, budget_ms=15000,
                   deepseek=False, candidates=None)
        result = bounded(job)
        self.assertEqual("PROVED", result["status"])
        self.assertEqual(SPEC, result["proof"])
        self.assertEqual("INPUT_ERROR", bounded({**job, "deepseek": True})["status"])

    def test_decoded_views(self):
        for name, source, correct in variants():
            if name not in ("first_-5_13", "recent_3_-7", "sample_trap"):
                continue
            with self.subTest(case=name):
                result = frequency(source, HALF.spec(), 0 if correct else 4)
                if correct:
                    view = result["selected_passes"]["membership"]["views"]["saved"]
                    self.assertEqual(tuple(map(int, name.split("_")[1:])),
                                     (view["scale"], view["offset"]))
                    self.assertIn("已验证来源", explain(result))
                else:
                    self.assertEqual("DISPROVED", result["status"])
