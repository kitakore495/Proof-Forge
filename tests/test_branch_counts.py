import itertools
import math
import unittest

from experiments.branch_audit import controls
from experiments.branch_cases import cases, SIGN
from experiments.count_suite import cases as original
from proof_forge.first_match import analyze


class BranchTests(unittest.TestCase):
    def test_reuse(self):
        tasks = list(cases())
        for a, b in zip(original(), tasks[:3], strict=True):
            self.assertNotEqual(a.source, b.source)
            self.assertEqual(a.spec, b.spec)
        self.assertEqual(tasks[3].spec, tasks[4].spec)
        for task in tasks:
            r = analyze(task.source, task.spec, 0)
            self.assertEqual(r["status"], "PROVED")
            self.assertEqual(r["checks"], dict.fromkeys(("init", "preserve", "exhausted"), "unsat"))

    def test_sign(self):
        for t in list(cases())[3:]:
            ns = {}
            exec(t.source, ns)
            for n in range(1, 5):
                for xs in itertools.product(range(-2, 3), repeat=n):
                    product = math.prod(xs)
                    self.assertEqual(ns["sign"](xs), (product > 0) - (product < 0))

    def test_bug(self):
        for task in controls():
            r = analyze(task.source, task.spec, 4)
            self.assertEqual(r["status"], "DISPROVED")
            ev = r["evidence"]
            self.assertNotEqual(ev["actual"], ev["expected"])
            if task.number == "1822":
                product = math.prod(ev["inputs"][0])
                self.assertEqual(ev["expected"], (product > 0) - (product < 0))

    def test_unrelated_modulus(self):
        src = """def cycle(xs, limit):
    turn = 0
    for x in xs:
        if x >= limit:
            turn = (turn + 1) % 5
    return turn
"""
        spec = '[counts]\nwhen = { chosen = "value >= limit" }\nresult = "chosen % 5"'
        self.assertEqual(analyze(src, spec, 0)["status"], "PROVED")
        self.assertEqual(analyze(src.replace("% 5", "% 4"), spec, 5)["status"], "DISPROVED")

    def test_guarded_chain(self):
        t = list(cases())[3]
        src = t.source.replace("return -1 if neg % 2 == 1 else 1",
                               "if neg % 2 == 1:\n        return -1\n    return 1")
        self.assertEqual(analyze(src, SIGN, 0)["status"], "PROVED")

    def test_unsupported_tail(self):
        source = list(cases())[3].source
        for tail in ["return", "z = 0", "return z\n        return 0",
                     "return missing", "return 0\n    else:\n        return 1",
                     "return open('x')"]:
            with self.assertRaises(ValueError):
                analyze(source.replace("return 0", tail), SIGN, 0)
        for expr in ["zeros // 0", "x", "unknown()", "zero.attr"]:
            with self.assertRaises(ValueError):
                analyze(source, SIGN.replace("else -1", "else " + expr), 1)
