import itertools
import json
import unittest
from unittest.mock import patch

import z3

from experiments.leetcode_suite import EX, tasks
from experiments.stream_review import GOALS, alternatives, errors, programs, spec
from proof_forge.check_cli import bounded
from proof_forge.intent import decode
from proof_forge.sequence import analyze_scan
from proof_forge.stream import EXAMPLES, Stream
from proof_forge.wizard import draft, preview


class StreamTests(unittest.TestCase):
    def test_frozen(self):
        for old, new in zip(tasks(), programs(), strict=True):
            self.assertEqual(old.source, new.source)
            if new.number not in GOALS:
                self.assertEqual(old.spec, new.spec)
                continue
            self.assertIsNone(old.spec)
            path = EX / ("stream_" + new.number)
            self.assertEqual(new.source, path.with_suffix(".py").read_text(encoding="utf8"))
            self.assertEqual(new.spec, path.with_suffix(".toml").read_text(encoding="utf8"))
            info = analyze_scan(new.source, new.spec, 0)
            self.assertEqual("PROVED", info["status"])
            self.assertTrue(info["termination"])
            self.assertEqual("PROVED", analyze_scan(new.source, info["proof"], 0)["status"])

    def test_two_objectives(self):
        for t in alternatives():
            self.assertEqual("PROVED", analyze_scan(t.source, t.spec, 0)["status"])

    def test_oracles(self):
        streams = {k: Stream(v) for k, v in GOALS.items()}
        for n in range(1, 6):
            for xs in itertools.product((-2, 0, 1), repeat=n):
                values = {
                    "1732": max(sum(xs[:j]) for j in range(n+1)),
                    "485": max(j-i for i in range(n+1) for j in range(i, n+1)
                               if all(x == 1 for x in xs[i:j])),
                    "2016": max([-1] + [b-a for i, a in enumerate(xs) for b in xs[i+1:] if b > a]),
                    "1749": max(abs(sum(xs[i:j])) for i in range(n) for j in range(i+1, n+1)),
                }
                for k, stream in streams.items():
                    self.assertEqual(values[k], stream.expected(xs))

    def test_new_compositions(self):
        for expr in ("low(prefix_sum(value))", "high(streak(value < 0))",
                     "prefix_sum(1 if value > 0 else 0)", "max(0, high(value)) - low(value)",
                     "streak(value == high(value))", "suffix(-value) + prefix_sum(value)"):
            stream = Stream(expr)
            state = None
            xs = [-3, 1, 1, 0, 4, -2]
            for n, x in enumerate(xs, 1):
                state = stream.advance(state, z3.IntVal(x))
                state = tuple(z3.simplify(v) for v in state)
                self.assertEqual(stream.expected(xs[:n]), state[-1].as_long())

    def test_generalization(self):
        src = """def count_positive(items):
    yes = 0
    for y in items:
        if y > 0:
            yes += 1
    return yes
"""
        goal = spec("prefix_sum(1 if value > 0 else 0)")
        self.assertEqual("PROVED", analyze_scan(src, goal, 0)["status"])
        self.assertEqual("DISPROVED", analyze_scan(src, spec("prefix_sum(value)"), 3)["status"])

    def test_counterexamples(self):
        for t in errors():
            info = analyze_scan(t.source, t.spec, 4)
            self.assertEqual("DISPROVED", info["status"])
            e = info["evidence"]
            self.assertNotEqual(e["expected"], e["actual"])
            self.assertGreater(e["depth"], 0)
        with patch("proof_forge.sequence._native", return_value=1234):
            t = next(errors())
            self.assertEqual("CHECK_ERROR", analyze_scan(t.source, t.spec, 2)["status"])

    def test_bad_goals(self):
        for expr in ("", "high(True)", "value == 0", "open('x')", "value[0]", "high()",
                     "streak(value)", "1 if value else 2", "max(1, value == 1)",
                     "min(x=value)", "high(" * 13 + "value" + ")" * 13):
            with self.assertRaises(ValueError):
                Stream(expr)
        t = next(errors())
        with self.assertRaises(ValueError):
            analyze_scan(t.source, t.spec + 'goal = "sum"', 1)
        with self.assertRaises(ValueError):
            Stream("value").expected([])

    def test_menu(self):
        for kind, (label, expr) in EXAMPLES.items():
            goal, _ = decode(json.dumps(dict(kind=kind, examples=[])))
            self.assertEqual(label, goal)
            t = next(p for p in programs() if GOALS.get(p.number) == expr)
            name, desc, text, samples, oracle = draft(t.source, label)
            self.assertEqual(t.spec, text)
            self.assertIn("非空整数列表", preview(name, desc, samples, oracle, []))

    def test_check(self):
        t = next(alternatives())
        r = bounded(dict(source=t.source, spec=t.spec, budget_ms=15000, bound=0,
                         deepseek=False, candidates=None))
        self.assertEqual("PROVED", r["status"])
        self.assertEqual(0, r["api_calls"])
