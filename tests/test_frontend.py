import inspect
import subprocess
import sys
import unittest

from examples.round_up import round_up
from examples.tournament import matches
from proof_forge.frontend import Unsupported, parse
from proof_forge.interpreter import StepLimit, run


def walk(n, initial):
    acc = initial
    while n > 0:
        n -= 1
        if n % 2 == 0 and not (acc < 0 or n == 2):
            acc += n * 2
        else:
            acc -= -3 * n
    return acc


class FrontendTests(unittest.TestCase):
    def test_tournament_vs_python(self):
        fn = parse(inspect.getsource(matches))
        for n in [*range(1, 201), 2**80 + 1]:
            self.assertEqual(run(fn, n), matches(n))

    def test_negative_division_vs_python(self):
        fn = parse(inspect.getsource(round_up))
        for x in range(-30, 31):
            for offset in range(-4, 5):
                self.assertEqual(run(fn, x, offset), round_up(x, offset))

    def test_sequential_updates_and_branches_vs_python(self):
        fn = parse(inspect.getsource(walk))
        for n in range(-1, 20):
            for initial in range(-3, 4):
                self.assertEqual(run(fn, n, initial), walk(n, initial))

    def test_trace_and_lines(self):
        fn = parse(inspect.getsource(matches))
        self.assertIn("L4     SET total", fn.listing())
        trace = []
        run(fn, 7, trace=lambda line, i, env: trace.append((line, i, env)))
        self.assertEqual(trace[1], (3, 1, {"n": 4, "total": 3}))
        self.assertEqual(trace[-1], (3, 3, {"n": 1, "total": 6}))

    def test_conservative_definite_assignment(self):
        for header in ("if", "while"):
            with self.assertRaisesRegex(Unsupported, "L4: x"):
                parse(f"def f(n):\n    {header} n > 0:\n        x = n\n    return x")
        with self.assertRaisesRegex(Unsupported, "L2: x"):
            parse("def f():\n    x += 1\n    return x")

    def test_reject_unsupported_expressions(self):
        for expr in ["True", "1.5", "n*n", "n / 2", "n // 0", "n % -2", "n // n",
                     "n[0]", "n.real", "abs(n)", "n > 0", "n ** 2", "other"]:
            with self.subTest(expr=expr), self.assertRaises(Unsupported):
                parse("def f(n):\n    return " + expr)

    def test_reject_unsupported_statements(self):
        for body in ["while n > 0:\n        break", "a = b = n",
                     "while n > 0:\n        while n > 1:\n            n -= 1",
                     "if n > 0:\n        return n", "while n > 0:\n        n -= 1\n    else:\n        n = 1",
                     "while n > 0:\n        n -= 1\n    while n < 0:\n        n += 1",
                     "if n:\n        n += 1", "import os", "n, x = n, 1"]:
            with self.subTest(body=body), self.assertRaises(Unsupported):
                parse(f"def f(n):\n    {body}\n    return n")

    def test_file_contract(self):
        for head in ["@decorator\ndef f(n)", "def f(n=1)", "def f(n: float)",
                     "def f(n, n)", "import os\ndef f(n)", "def f(*n)"]:
            with self.subTest(head=head), self.assertRaises(Unsupported):
                parse(head + ":\n    return n")

    def test_compiler_errors_have_locations(self):
        for text, line in [("def f(n, n): return n", 1),
                           ("def f(n):\n    __debug__ = n\n    return n", 2),
                           ("def f(n):\n    return (", 2)]:
            with self.assertRaises(Unsupported) as error:
                parse(text)
            self.assertEqual(error.exception.line, line)

    def test_step_budget(self):
        fn = parse(inspect.getsource(matches))
        self.assertEqual(run(fn, 1, max_iterations=0), 0)
        self.assertEqual(run(fn, 7, max_iterations=3), 6)
        with self.assertRaises(StepLimit):
            run(fn, 7, max_iterations=2)
        stuck = parse("def f(n):\n    while n > 0:\n        n += 0\n    return n")
        with self.assertRaises(StepLimit):
            run(stuck, 1, max_iterations=2)

    def test_inputs(self):
        fn = parse(inspect.getsource(matches))
        for args in [(), (True,), (1, 2), ("7",)]:
            with self.assertRaises(ValueError):
                run(fn, *args)

    def test_cli(self):
        for args, code, marker in [
            (["examples/tournament.py", "--run", "7"], 0, "IR 返回值：6"),
            (["examples/tournament.py", "--run", "7", "--max-iterations", "1"], 1, "UNKNOWN"),
            (["proof_forge/core.py"], 2, "INPUT_ERROR"),
        ]:
            p = subprocess.run([sys.executable, "-m", "proof_forge", "inspect", *args],
                               capture_output=True, encoding="utf-8")
            self.assertEqual(p.returncode, code, p.stderr)
            self.assertIn(marker, p.stdout)
            self.assertNotIn("PROVED", p.stdout)
