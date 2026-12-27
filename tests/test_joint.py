import copy
import unittest
from unittest.mock import patch

from experiments.joint_review import check, plans, review, suites, LIMIT


class JointTests(unittest.TestCase):
    def test_no_literals_and_no_transfer(self):
        schedules = plans("x >= y", ["x == y"])
        self.assertEqual(schedules, dict(base=[], model=[], joint=[]))
        schedules = plans("x >= 0", ["x >= y"])
        self.assertEqual(len(schedules["base"]), 2)
        self.assertFalse(schedules["model"])
        self.assertEqual(len(schedules["joint"]), 4)

    def test_fixed_budget(self):
        self.assertEqual(LIMIT, 8)
        seen = {}
        with patch("experiments.patch_review.ask", side_effect=AssertionError):
            for label, t, i, archive in suites():
                row = review(t, i, archive)
                for mode, edits in row.get("strategies", {}).items():
                    self.assertLessEqual(len(edits), LIMIT)
                    self.assertEqual(len({e["invariant"] for e in edits}), len(edits))
                    for e in edits:
                        if e["status"] == "PROVED":
                            self.assertEqual(e["domain"], "sat")
                            self.assertEqual(len(e["checks"]), 5)
                            self.assertEqual(set(e["checks"].values()), {"unsat"})
                            seen.setdefault((label, mode), set()).add(t.number)
        self.assertEqual(seen, {("previous", "base"): {"exchange"},
                                ("new", "base"): {"reserve"}, ("new", "model"): {"reserve"}})

    def test_changed_prompt_and_illegal_edit(self):
        _, t, i, archive = next(suites())
        changed = copy.deepcopy(archive)
        changed["responses"]["append"]["prompt_hash"] = ""
        with self.assertRaises(ValueError):
            review(t, i, changed)
        self.assertEqual(check(t, "n", "n // 0 == 0")["status"], "INVALID")
