from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from experiments.v4_cases import examples, fresh
from experiments.v4_review import samples
from proof_forge.check_cli import bounded, main
from proof_forge.notebook import render
from proof_forge.pipeline import analyze
from proof_forge.recheck import integer_report, load_report, sequence_spec
from proof_forge.vocabulary import clauses

EX = Path(__file__).resolve().parents[1] / "examples"


def job(t, **extra):
    return dict(source=t.source, spec=t.spec, bound=0, candidates=None,
                budget_ms=15000, deepseek=False, **extra)


class V4Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.task = next(examples())
        cls.result = bounded(job(cls.task))

    def test_success(self):
        self.assertEqual(self.result["version"], "4.3")
        self.assertEqual(self.result["selected"]["method"], "compose")
        self.assertEqual(self.result["status"], "PROVED")
        self.assertEqual(len(self.result["composition"]["chosen"]), 3)
        data = bounded(job(self.task, recheck=json.dumps(self.result)))
        self.assertEqual(data["minimum"], 3)
        self.assertEqual(data["status"], "PROVED")
        self.assertEqual(data["api_calls"], 0)

    def test_tamper(self):
        raw = json.dumps(self.result)
        t = self.task
        with self.assertRaises(ValueError):
            load_report(t.source + "# changed", t.spec, raw)
        with self.assertRaises(ValueError):
            load_report(t.source, t.spec + "# changed", raw)
        report = deepcopy(self.result)
        report["composition"]["samples"] = []
        with self.assertRaises(ValueError):
            integer_report(t.source, t.spec, report, 500)
        report = deepcopy(self.result)
        report["proof"] = report["proof"].replace("result ==", "result >=")
        with self.assertRaises(ValueError):
            integer_report(t.source, t.spec, report, 500)
        report = deepcopy(self.result)
        report["proof"] = report["proof"].replace("high - low", "0")
        self.assertNotEqual(integer_report(t.source, t.spec, report, 500)["status"], "PROVED")

    def test_no_goal_swap(self):
        with self.assertRaises(ValueError):
            sequence_spec('[sequence]\ngoal = "sum"', {"proof": '[sequence]\ngoal = "maximum"'})

    def test_safe_html(self):
        hostile = '<script>alert(1)</script>'
        html = render(dict(self.result, function=hostile), hostile)
        self.assertNotIn(hostile, html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("最少补充 3", html)

    def test_cli_outputs(self):
        with tempfile.TemporaryDirectory() as tmp, patch("builtins.print"):
            p = Path(tmp)
            src = str(EX / "odd_interval.py")
            report, html = str(p/"report.json"), str(p/"notes.html")
            self.assertEqual(main([src, "--json", report, "--html", html]), 0)
            self.assertEqual(main([src, "--html", html]), 2)
            self.assertEqual(main([src, "--recheck", report]), 0)
            self.assertEqual(main([src, "--recheck", report, "--save-proof", str(p/"fake")]), 2)
            self.assertFalse((p/"fake").exists())

    def test_empty_domain_and_bug(self):
        t = self.task
        bad = analyze(t.source.replace("low += 2", "low += 3"), t.spec, bound=6)
        self.assertEqual(bad["status"], "DISPROVED")
        self.assertNotIn("composition", bad)
        empty = analyze(t.source, t.spec.replace("old_low >= 0", "old_low != old_low"))
        self.assertEqual(empty["status"], "INVALID_SPEC")

    def test_mixed_answers_in_check(self):
        # Each candidate is false as a whole. The useful fragment can be salvaged.
        task = next(t for t in fresh()
                    if t.number == "queue")
        bad = [{"rank": "n", "invariant": "last == now - 3 or now == 0"},
               {"rank": "n", "invariant": "n < 0"}]
        first = analyze(task.source, task.spec, bound=0, candidates=json.dumps(bad), classic=True)
        self.assertEqual(first["status"], "UNKNOWN")
        data = analyze(task.source, task.spec, bound=0, candidates=json.dumps(bad))
        self.assertEqual(data["status"], "PROVED")
        self.assertEqual(data["selected"]["method"], "compose")
        self.assertEqual(data["api_calls"], 0)

    def test_archive_and_contract(self):
        self.assertEqual(len(samples()), 3)
        self.assertEqual(len(list(clauses("n >= 0 and (n < 1 or n > 1)"))), 2)
        with patch("proof_forge.provider.configured_key", side_effect=AssertionError):
            self.assertEqual(analyze(self.task.source, self.task.spec, bound=0,
                                     deepseek=True)["api_calls"], 0)

    def test_exhaustion_replay(self):
        task = next(t for t in fresh() if t.number == "phase")
        data = bounded(job(task))
        self.assertEqual(data["status"], "UNKNOWN")
        replay = bounded(job(task, recheck=json.dumps(data)))
        self.assertEqual(replay["status"], "UNKNOWN")
        self.assertEqual(replay["rechecked"], "exhausted")
        data["composition"]["samples"] = []
        self.assertEqual(bounded(job(task, recheck=json.dumps(data)))["status"], "INPUT_ERROR")
