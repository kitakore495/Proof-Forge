import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from experiments import budget as b


class BudgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prepared = b.prepare()
        cls.jobs = b.schedule(cls.prepared)

    def test_balanced_schedule(self):
        self.assertEqual(len(self.jobs), 48)
        self.assertEqual(self.jobs, b.schedule(self.prepared))
        self.assertEqual(len({job[:3] for job in self.jobs}), 48)
        for name in self.prepared:
            msgs = {(a, i): m for n, a, i, m in self.jobs if n == name}
            for arm in b.ARMS:
                for i, side in enumerate(arm):
                    self.assertEqual(msgs[arm, i], msgs[side * 2, 0])
            self.assertNotEqual(msgs["AB", 0], msgs["AB", 1])

    def test_individual_candidates(self):
        fn, specs = self.prepared["refund"]
        def check(inv):
            data = dict(content=json.dumps(dict(invariant=inv, rank="n")))
            return b.check(fn, specs, data)["status"]
        self.assertEqual(check("n >= 0 and cash + 6 * n == old_cash + 6 * old_n"), "PASS")
        self.assertEqual(check("n >= 0"), "FAIL")
        self.assertEqual(check("f()"), "INVALID")
        self.assertEqual(b.check(fn, specs, {"error": "offline"})["status"], "REQUEST_ERROR")

    def test_failed_capture(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"DEEPSEEK_API_KEY": "test"}):
            path = Path(tmp) / "data"
            error = OSError()
            error.code = 401
            with patch.object(b, "request", side_effect=error) as request:
                b.capture(path)
                self.assertEqual(request.call_count, 1)
                with self.assertRaises(FileExistsError):
                    b.capture(path)
            with self.assertRaises(ValueError):
                list(b.evaluate(path))

    def test_scoring_and_stale(self):
        lines = []
        for name, arm, slot, msg in self.jobs:
            row = dict(case=name, arm=arm, slot=slot, digest=b.digest(msg), temperature=b.TEMP)
            if name == "refund" and arm == "AB" and slot == 1:
                row["content"] = json.dumps(dict(invariant="n >= 0 and cash + 6*n == old_cash + 6*old_n", rank="n"))
            else:
                row["content"] = "not JSON"
            lines.append(json.dumps(row))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "data"
            path.write_text("\n".join(lines))
            self.assertEqual(sum(row["delta"] for row in b.evaluate(path)), 1)
            for bad in (lines + lines[:1], lines[1:], [lines[0].replace("0.6", "0.1")] + lines[1:]):
                path.write_text("\n".join(bad))
                with self.assertRaises(ValueError):
                    list(b.evaluate(path))

    def test_frozen_report(self):
        from experiments.budget_report import summarize
        results = summarize(b.evaluate(Path(b.__file__).with_name("budget_samples.jsonl")))
        self.assertEqual([results[a]["count"] for a in b.ARMS], [5, 4, 4])
        self.assertEqual(results["mean_delta"], -0.0625)
        self.assertEqual(results["AB_vs_BB"], {"gained": ["spend"], "lost": ["week"]})
        self.assertEqual(sum(results[a]["violations"]["exit"] for a in b.ARMS), 21)
        self.assertEqual(results["AB"]["outcomes"]["INVALID"], 2)
