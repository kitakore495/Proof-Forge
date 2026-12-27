import copy
import unittest
from unittest.mock import patch

from experiments.adaptive_review import ROOT, read
from experiments.budget_cases import cases, LIMIT
from experiments.budget_review import review


class LocalEditTests(unittest.TestCase):
    def test_frozen(self):
        rows = read(ROOT / "local_edit_samples.jsonl")
        self.assertEqual(len(rows), 6)
        self.assertEqual(LIMIT, 8)
        totals = [0, 0, 0]
        with patch("experiments.patch_review.ask", side_effect=AssertionError):
            for i, (t, row) in enumerate(zip(cases(), rows, strict=True)):
                result = review(t, i, row)
                for mode, r in result["repairs"].items():
                    original = result["arms"][mode]
                    expected = original["cross"] if mode == "replace" else original
                    self.assertEqual(expected["checks"], r["first"]["checks"])
                    self.assertLessEqual(len(r["edits"]), LIMIT)
                    totals[0] += int(r["first"]["status"] == "PROVED")
                    totals[1] += len(r["edits"])
                    totals[2] += sum(e["status"] == "PROVED" for e in r["edits"])
                    if r["first"]["status"] == "PROVED":
                        self.assertEqual(r["edits"], [])
                        self.assertEqual(set(r["first"]["checks"].values()), {"unsat"})
        self.assertEqual(totals, [4, 46, 0])

    def test_drift(self):
        row = read(ROOT / "local_edit_samples.jsonl")[0]
        task = next(cases())
        bad = copy.deepcopy(row)
        bad["responses"]["append"]["prompt_hash"] = ""
        with self.assertRaises(ValueError):
            review(task, 0, bad)
        bad = copy.deepcopy(row)
        bad["seed"]["checks"]["exit"] = "unsat"
        with self.assertRaises(ValueError):
            review(task, 0, bad)
