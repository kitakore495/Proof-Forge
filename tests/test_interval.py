import itertools
import json
import unittest
from unittest.mock import patch

from experiments.interval_review import (BINARY, EQUAL, FILTER, HOURS, INSERT, LOWER, TARGET,
                                         UPPER, WINDOW, controls, programs)
from proof_forge.check_cli import bounded, explain
from proof_forge.desktop import summary
from proof_forge.first_match import analyze as indexed
from proof_forge.interval import analyze
from proof_forge.intent import decode
from proof_forge.wizard import draft, preview


class IntervalTests(unittest.TestCase):
    def test_report_keys(self):
        from experiments.leetcode_review import digest
        suite = [*programs(), *controls()]
        self.assertEqual(31, len({digest(t) for t in suite}))

    def test_704(self):
        self.assertEqual(BINARY, next(t.source for t in programs() if t.number == "704"))
        r = analyze(BINARY, EQUAL, 0)
        self.assertEqual(7, len(r["interval_proof"]["checks"]))
        self.assertEqual({"unsat"}, set(r["interval_proof"]["checks"].values()))
        self.assertTrue(r["termination"])
        self.assertEqual("PROVED", analyze(BINARY, r["proof"], 0)["status"])

    def test_variations(self):
        self.assertEqual(1, analyze(INSERT, LOWER, 0)["interval_proof"]["shift"])
        src = BINARY.replace("lo < len(nums) and nums[lo] == target",
                             "not (lo >= len(nums) or nums[lo] != target)")
        self.assertEqual("PROVED", analyze(src, EQUAL, 0)["status"])
        for src, goal in [(INSERT, LOWER), (INSERT.replace("target >", "target >="), UPPER),
                          (BINARY, EQUAL)]:
            self.assertEqual("PROVED", analyze(src, goal, 0)["status"])
            scope = {}
            exec(src, scope)
            fn = scope.get("search", scope.get("searchInsert"))
            for n in range(7):
                for xs in itertools.combinations_with_replacement((-2, 0, 3), n):
                    for target in range(-3, 5):
                        if goal == EQUAL:
                            expected = xs.index(target) if target in xs else -1
                        else:
                            expected = sum(v < target if goal == LOWER else v <= target for v in xs)
                        self.assertEqual(expected, fn(list(xs), target))

    def test_failures(self):
        samples = {t.number: t for t in controls()}
        for key in ("bad_return", "skip_tie", "unguarded"):
            t = samples[key]
            r = analyze(t.source, t.spec, 2)
            self.assertEqual("DISPROVED", r["status"])
            if key == "unguarded":
                self.assertEqual("INDEX_ERROR", r["evidence"]["status"])
                self.assertIn("IndexError", explain(r))
                self.assertIn("IndexError", summary(r)[1])
        r = analyze(samples["stalled"].source, EQUAL, 3)
        self.assertTrue(r["repeated_state"])
        self.assertEqual("UNKNOWN", r["status"])
        self.assertNotIn("evidence", r)
        self.assertIn("decrease", r["attempts"][0]["checks"])

    def test_index(self):
        r = analyze(INSERT.replace("nums[p]", "nums[-1]"), LOWER, 2)
        self.assertEqual("UNKNOWN", r["status"])
        self.assertIn("index_warning", r)
        self.assertEqual("body_index", r["attempts"][1]["failed"])
        unsafe = BINARY.replace("lo < len(nums) and nums[lo] == target",
                                "nums[lo] == target and lo < len(nums)")
        self.assertEqual("INDEX_ERROR", analyze(unsafe, EQUAL, 0)["evidence"]["status"])
        with patch("proof_forge.interval._native", return_value=7):
            self.assertEqual("UNKNOWN", analyze(unsafe, EQUAL, 0)["status"])

    def test_unsupported(self):
        for old, new in [("mid = ", "target = "), ("nums[mid]", "nums[mid] + 1"),
                         ("nums[mid]", "nums[lo:hi]"), ("hi = mid", "nums[0] = 5"),
                         ("len(nums)", "sum(nums)"), ("return lo", "return target"),
                         ("return lo", "return print(lo)"), ("nums, target", "nums, target=1"),
                         ("nums, target", "nums, target, third"), ("mid =", "len =")]:
            with self.subTest(new=new), self.assertRaises(ValueError):
                analyze(BINARY.replace(old, new), EQUAL, 2)
        for goal in [EQUAL + "extra = 1", '[interval]\ngoal = "anything"', EQUAL + "[extra]"]:
            with self.assertRaises(ValueError):
                analyze(BINARY, goal, 2)

    def test_read_only(self):
        self.assertEqual("PROVED", indexed(FILTER, WINDOW, 0)["status"])
        result = indexed(FILTER.replace("i < stop", "i <= stop"), WINDOW, 3)
        self.assertEqual("DISPROVED", result["status"])
        xs, start, stop, minimum = result["evidence"]["inputs"]
        expected = sum(start <= i < stop and x >= minimum for i, x in enumerate(xs))
        self.assertEqual(expected, result["evidence"]["expected"])
        for src in [HOURS.replace("total = 0", "target = 0"),
                    HOURS.replace("target", "index"), HOURS.replace("target: int", "target: str"),
                    HOURS.replace("i, h", "target, h")]:
            with self.assertRaises(ValueError):
                indexed(src, TARGET, 2)

    def test_first_hit(self):
        src = """def locate(xs, cutoff):
    for i, x in enumerate(xs):
        if x > cutoff:
            return i
    return -1
"""
        spec = '[first_match]\nwhen = "value > cutoff"'
        self.assertEqual("PROVED", indexed(src, spec, 0)["status"])
        self.assertEqual("DISPROVED", indexed(src.replace(">", ">="), spec, 3)["status"])

    def test_cli_and_preview(self):
        job = dict(source=BINARY, spec=EQUAL, bound=0, budget_ms=15000,
                   deepseek=False, candidates=None)
        self.assertEqual("PROVED", bounded(job)["status"])
        self.assertEqual("INPUT_ERROR", bounded({**job, "deepseek": True})["status"])
        label, examples = decode(json.dumps(dict(kind="first_equal", examples=[[[[1, 2, 2], 2], 1]])))
        name, desc, spec, samples, oracle = draft(BINARY, label)
        self.assertEqual(EQUAL, spec)
        self.assertIn("样例一致", preview(name, desc, samples, oracle, examples))
        with self.assertRaises(ValueError):
            oracle([[2, 1], 1])
