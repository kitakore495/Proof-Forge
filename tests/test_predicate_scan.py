import json
import unittest
from unittest.mock import patch

from experiments.interval_review import example
from proof_forge.check_cli import bounded, explain
from proof_forge.predicate_scan import analyze, lower

ALERT, SPEC = example("buffer_alert")
UPPER = """def safe(xs, cap):
    for i, x in enumerate(xs):
        if x >= cap:
            return False
    return True
"""
RULE = '[predicate_scan]\nresult="none"\nwhen="value >= cap"'


class Decisions(unittest.TestCase):
    def test_direct_and_indexed(self):
        for src, spec in [(ALERT, SPEC), (UPPER, RULE),
                          (ALERT.replace("level", "_position"), SPEC)]:
            result = analyze(src, spec, 3)
            self.assertEqual(result["status"], "PROVED", result)
            self.assertIn("布尔", explain(result))

    def test_real_boolean(self):
        for src, spec in [(ALERT.replace("< 0", "<= 0"), SPEC), (UPPER.replace(">=", ">"), RULE)]:
            result = analyze(src, spec, 3)
            self.assertEqual(result["status"], "DISPROVED", result)
            e = result["evidence"]
            self.assertIs(type(e["actual"]), bool)
            self.assertIsNot(e["actual"], e["expected"])

    def test_different_hit_does_not_disprove(self):
        src = UPPER.replace("x >= cap", "i == 0 and len(xs) > 1").replace(
            "    for", "    n = len(xs)\n    for").replace("and len(xs)", "and n")
        spec = RULE.replace("value >= cap", "index == 1")
        result = analyze(src, spec, 3)
        self.assertEqual(result["status"], "UNKNOWN", result)
        self.assertNotIn("evidence", result)

    def test_invalid(self):
        for src in [UPPER.replace("return True", "return 1"),
                    UPPER.replace("if x", "i += 1\n        if x"),
                    UPPER.replace("enumerate(xs)", "enumerate(xs, 1)"),
                    UPPER.replace("return False", "return 0")]:
            with self.assertRaises(ValueError):
                lower(src, False)
        with self.assertRaises(ValueError):
            analyze(UPPER, RULE.replace("none", "exists"), 3)

    def test_native_disagreement(self):
        with patch("proof_forge.predicate_scan.native", return_value=None):
            self.assertEqual(analyze(UPPER.replace(">=", ">"), RULE, 3)["status"], "CHECK_ERROR")

    def test_archive(self):
        job = dict(source=ALERT, spec=SPEC, deepseek=False, candidates=None, bound=0, budget_ms=10000)
        r = bounded(job)
        self.assertEqual(r["status"], "PROVED", r)
        self.assertEqual(bounded(dict(job, recheck=json.dumps(r)))["replay_kind"], "target")
