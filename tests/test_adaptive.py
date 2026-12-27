import copy
import unittest
from dataclasses import replace
from unittest.mock import patch

import z3

from experiments.fresh_review import tasks
from experiments.adaptive_review import ROOT, failures, read, score, trial
from experiments.leetcode_review import audit
from proof_forge.core import Loop, Report, Check
from proof_forge.refinement import diagnose


class DiagnosticTests(unittest.TestCase):
    def setUp(self):
        n, i = z3.Ints("old_n i")
        self.i = i
        self.loop = Loop((n,), (i,), n >= 0, (n,), i > 0, (i-1,), i == 0, i >= 0, i)

    def test_proved_and_timeout_have_no_sample(self):
        self.assertIsNone(diagnose(self.loop))
        report = Report(Check("sat"), {"init": Check("timeout")})
        with patch("proof_forge.refinement.verify", return_value=report):
            self.assertIsNone(diagnose(self.loop))

    def test_kinds(self):
        i = self.i
        for name, changes in [
                ("init", dict(invariant=i > 0)),
                ("preserve", dict(step=(i-2,))),
                ("exit", dict(invariant=i >= -1)),
                ("lower_bound", dict(rank=-i)),
                ("decrease", dict(rank=i*0))]:
            with self.subTest(obligation=name):
                loop = replace(self.loop, **changes)
                row = diagnose(loop)
                self.assertEqual(row["event"]["obligation"], name)
                self.assertEqual(row, diagnose(loop, row))
                if name == "preserve":
                    self.assertEqual(row["event"]["before"]["i"], 1)
                    self.assertEqual(row["event"]["after"]["i"], -1)

    def test_forged(self):
        loop = replace(self.loop, invariant=self.i > 0)
        for assignment in ({}, {"old_n": False}, {"old_n": 10}):
            with self.assertRaises(ValueError):
                diagnose(loop, dict(values=assignment))
        row = diagnose(loop)
        row["event"]["before"]["i"] = 200
        with self.assertRaises(ValueError):
            diagnose(loop, row)

    def test_replay(self):
        samples = read(ROOT / "adaptive_samples.jsonl")
        self.assertEqual(11, len(samples))
        with patch("experiments.adaptive_review.ask", side_effect=AssertionError):
            for i, (job, saved) in enumerate(zip(failures(), samples, strict=True)):
                self.assertEqual(saved, trial(*job, i, saved))
                for arm in saved["scores"].values():
                    if arm["status"] == "PROVED":
                        self.assertEqual(5, len(arm["checks"]))
                        self.assertEqual({"unsat"}, set(arm["checks"].values()))
                if i == 0:
                    forged = copy.deepcopy(saved)
                    forged["answers"]["retry"]["prompt_hash"] = ""
                    with self.assertRaises(ValueError):
                        trial(*job, i, forged)
                    task, row, _ = job
                    for answer, expected in [({}, "NO_PROPOSAL"),
                                             ({"condition": "danger()"}, "INVALID")]:
                        self.assertEqual(score(task, row["seed"], answer)["status"], expected)

    def test_fresh(self):
        rows = [audit(t) for t in tasks()]
        self.assertEqual(len({r["digest"] for r in rows}), 4)
        self.assertEqual(rows[0]["status"], "PROVED")
        self.assertTrue(all(r["status"] != "PROVED" for r in rows[1:]))
