import ast
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from experiments.leetcode_ablation import expand
from experiments.leetcode_review import audit, assist, digest, eligible, message, propose, run
from experiments.leetcode_suite import URLS, controls, tasks
from experiments.leetcode_witnesses import WITNESSES


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.primary = {t.number: t for t in tasks()}

    def test_scope(self):
        suite = [*tasks(), *controls()]
        self.assertEqual(set(URLS), set(self.primary))
        self.assertEqual(21, len(self.primary))
        self.assertEqual(31, len({t.key for t in suite}))
        self.assertEqual(6, sum(t.variant == "bug" for t in suite))
        self.assertEqual(11, sum(t.spec is not None for t in tasks()))
        self.assertEqual(7, sum(t.group == "history" for t in tasks()))
        self.assertTrue(all("[proof]" not in (t.spec or "") for t in suite))

    def test_solution_sanity(self):
        # Execute only repository-owned fixtures, never model responses.
        examples = {
            "53": (([-2, 3, -1, 4],), 6), "121": (([5, 1, 4],), 3),
            "198": (([4, 6, 3],), 7), "724": (([4, -2, 0, 2],), 0),
            "2270": (([0, 0],), 1), "17.10": (([2, 1, 2],), 2),
            "1688": ((9,), 8), "1991": (([1, 1, 0, 2],), 2),
            "1523": ((2, 3), 1), "2739": ((9, 3), 110),
            "2651": ((1, 23), 0), "1732": (([-3, 7, -1],), 4),
            "485": (([0, 1, 1, 0, 1],), 2), "2016": (([4, 3, 3],), -1),
            "1749": (([2, -7, -2, 3],), 9), "69": ((15,), 3),
            "704": (([-2, 2, 7], 2), 1), "11": (([2, 3, 3, 1],), 4),
            "560": (([1, -1, 0], 0), 3), "1": (([5, 1, 2], 7), [0, 2]),
            "238": (([2, 0, 4],), [0, 8, 0]),
        }
        for t in (*tasks(), *controls()):
            if t.variant == "bug":
                continue
            args, expected = examples[t.number]
            scope = {}
            exec(t.source, scope)
            self.assertEqual(expected, scope[ast.parse(t.source).body[0].name](*args), t.key)

    def test_gaps_not_proofs(self):
        for t in tasks():
            if not t.spec:
                self.assertTrue(t.gap)
                gap = "SPEC_GAP" if t.number in ("1732", "485", "2016", "1749") else "FRONTEND_AND_SPEC"
                self.assertEqual(gap, audit(t)["status"])

    def test_reject_case_drift(self):
        with self.assertRaises(ValueError):
            assist(self.primary["724"], dict(key="724/primary", digest="changed"))

    def test_model_proposal_does_not_decide(self):
        t = self.primary["1523"]
        row = dict(status="UNKNOWN", result=dict(selected=dict(invariant="count >= 0",
                   rank="high-low", failures=[dict(obligation="exit")])))
        self.assertTrue(eligible(t, row))
        self.assertNotIn("obligation", message(t, row, "direct"))
        self.assertIn("obligation", message(t, row, "feedback"))
        with patch("experiments.leetcode_review.provider.request",
                   return_value=dict(model="mock", content='{"status":"PROVED"}')):
            self.assertEqual("NO_PROPOSAL", propose(t, row, "direct", "mock")["status"])

    def test_archived_proposals(self):
        suite = {t.key: t for t in (*tasks(), *controls())}
        path = Path(__file__).parents[1] / "experiments" / "leetcode_proposals.jsonl"
        proposals = [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]
        self.assertEqual(4, len(proposals))
        for p in proposals:
            self.assertEqual(digest(suite[p["key"]]), p["digest"])

    def test_witnesses(self):
        for t in (*tasks(), *controls()):
            if t.key in WITNESSES:
                result = run(t, WITNESSES[t.key])
                self.assertEqual("PROVED", result["status"])
                self.assertEqual("candidate#1", result["selected"]["method"])

    def test_conditional_expansion(self):
        self.assertNotIn(" if ", expand("x == (1 if y > 2 else 3)"))
        with self.assertRaises(ValueError):
            expand("x == (1 if y > 2 else (3 if y == 2 else 4))")
