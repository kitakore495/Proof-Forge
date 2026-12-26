import io
from contextlib import redirect_stdout
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import z3

from proof_forge.check_cli import explain
from proof_forge.sequence import analyze_scan, expected, GOALS, EMPTY, reference, initial_reference
from proof_forge.wizard import draft, main

EX = Path(__file__).resolve().parents[1] / "examples"
STOCK = (EX / "profit.py").read_text()
BUG = (EX / "profit_bug.py").read_text()
KADANE = (EX / "kadane.py").read_text()
SUM = "def f(a):\n s = 0\n for x in a:\n  s += x\n return s\n"


def run_scan(src, kind="profit", bound=0):
    return analyze_scan(src, f'[sequence]\ngoal="{kind}"', bound)


class SequenceTests(unittest.TestCase):
    def test_reference_vs_enumeration(self):
        for kind in GOALS:
            for size in range(0 if kind in EMPTY else 1, 5):
                for xs in product((-2, 0, 3), repeat=size):
                    state = initial_reference(kind, z3.IntVal(xs[0] if xs else 0))
                    for x in xs[0 if kind in EMPTY else 1:]:
                        state = reference(kind, state, z3.IntVal(x))
                    self.assertEqual(expected(kind, xs), z3.simplify(state[-1]).as_long(), (kind, xs))

    def test_proved_without_search(self):
        for src, kind in [(STOCK, "profit"), (KADANE, "nonempty"), (SUM, "sum"),
                          (SUM.replace("s = 0", "s = a[0]").replace("s += x", "s = max(s, x)"), "maximum"),
                          (KADANE.replace("nums[0]", "0").replace("tail += x", "tail = max(0, tail+x)"), "segment")]:
            result = run_scan(src, kind)
            self.assertEqual("PROVED", result["status"])
            self.assertIn("前缀", explain(result))

    def test_min_max_renamed_reordered(self):
        src = """def f(xs):
    gain = 0
    floor = xs[0]
    for x in xs:
        gain = max(gain, x-floor)
        floor = min(floor, x)
    return gain"""
        self.assertEqual(("floor", "gain"), run_scan(src)["mapping"])
        self.assertEqual("DISPROVED", run_scan(src.replace("x-floor", "floor-x"), bound=3)["status"])

    def test_replayed_bug(self):
        result = run_scan(BUG, bound=3)
        self.assertEqual("DISPROVED", result["status"])
        self.assertEqual(3, result["evidence"]["depth"])
        self.assertIn("已重放", explain(result))

    def test_limited_search(self):
        self.assertEqual("UNKNOWN", run_scan(BUG, bound=2)["status"])
        self.assertEqual("UNKNOWN", run_scan(SUM.replace("s += x", "s -= x").replace("return s", "return -s"), "sum", 5)["status"])

    def test_empty_counterexample(self):
        self.assertEqual([[]], run_scan(SUM.replace("s = 0", "s = 1"), "sum")["evidence"]["inputs"])

    def test_reject(self):
        for src in [SUM.replace("s = 0", "s = a[0]"), SUM.replace("s += x", "a[0] = x"),
                    SUM.replace("s = 0", "s = 1; s = 0"), SUM.replace("s += x", "a = x"),
                    SUM.replace("s += x", "max = x; s = max(s,x)"), SUM.replace("s += x", "print(x)")]:
            with self.assertRaises(ValueError):
                run_scan(src, "sum")

    def test_wrong_empty_policy(self):
        with self.assertRaises(ValueError):
            draft(KADANE, "最大连续子数组和")
        self.assertEqual(-2, draft(KADANE, "最大连续子数组和（非空）")[-1]([-5, -2]))

    def test_integer_templates(self):
        for goal, want in [("单败淘汰赛场数", 4), ("每页 2 条", 3), ("除以2的余数", 1), ("每2个得3分", 6)]:
            self.assertEqual(want, draft("def f(n): return n", goal)[-1](5))

    def test_confirmation(self):
        with TemporaryDirectory() as folder, redirect_stdout(io.StringIO()) as buf:
            src = Path(folder) / "test.py"
            src.write_text(BUG)
            target = src.with_suffix(".toml")
            args = [str(src), "--goal", "一次买卖股票的最大利润"]
            with patch("sys.stdin.isatty", return_value=False):
                self.assertEqual(0, main(args))
            self.assertEqual(2, main(args + ["--confirm", "--example", "[0,1,2]=3"]))
            self.assertFalse(target.exists())
            with patch("builtins.input", return_value="1"):
                self.assertEqual(0, main([str(src), "--confirm", "--example", "[5,2]=0"]))
            self.assertIn("与样例相符", buf.getvalue())
            self.assertEqual(2, main(args + ["--confirm"]))
            self.assertEqual((EX / "profit.toml").read_text(), target.read_text())
