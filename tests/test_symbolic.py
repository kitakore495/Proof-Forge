import subprocess
import sys
import unittest
from pathlib import Path
from textwrap import dedent

import z3

from proof_forge.core import verify
from proof_forge.frontend import parse
from proof_forge.symbolic import build
from proof_forge.tournament import tournament

ROOT = Path(__file__).resolve().parents[1] / "examples"


def example(name, ext="py"):
    return (ROOT / f"{name}.{ext}").read_text(encoding="utf-8")


SOURCE = example("tournament")
SPEC = example("tournament", "toml")


class SymbolicTests(unittest.TestCase):
    def test_end_to_end(self):
        for name in ("tournament", "batches", "round_up"):
            model = build(parse(example(name)), example(name, "toml"))
            self.assertEqual(verify(model).verdict, "PROVED")
            self.assertEqual(len(model.obligations()), 1 if name == "round_up" else 5)

    def test_equivalent_to_manual_model_for_all_states(self):
        manual = tournament()
        auto = build(parse(SOURCE), SPEC)
        rename = tuple(zip(manual.inputs + manual.state, auto.inputs + auto.state, strict=True))
        def fields(m):
            return (m.pre, *m.init, m.guard, *m.step, m.post, m.invariant, m.rank)
        differences = [z3.substitute(a, *rename) != b
                       for a, b in zip(fields(manual), fields(auto), strict=True)]
        solver = z3.Solver()
        solver.set(timeout=5000)
        solver.add(z3.Or(*differences))
        self.assertEqual(solver.check(), z3.unsat)

    def test_missing_conservation(self):
        model = build(parse(SOURCE), example("tournament_weak", "toml"))
        report = verify(model)
        self.assertTrue(report.termination)
        self.assertEqual(report.verdict, "UNKNOWN")
        self.assertEqual(report.checks["exit"].status, "sat")

    def test_mutation_is_not_a_replayed_bug(self):
        program = SOURCE.replace("(n + 1) // 2", "n // 2")
        report = verify(build(parse(program), SPEC))
        self.assertEqual(report.checks["preserve"].status, "sat")
        self.assertEqual(report.verdict, "UNKNOWN")

    def test_flat_rank(self):
        report = verify(build(parse(SOURCE), SPEC.replace('rank = "n - 1"', 'rank = "0"')))
        self.assertTrue(report.partial)
        self.assertFalse(report.termination)

    def test_empty_pre(self):
        model = build(parse(SOURCE), SPEC.replace("old_n >= 1", "old_n < old_n"))
        self.assertEqual(verify(model).verdict, "INVALID_SPEC")

    def test_sequence_inside_loop_and_after_exit(self):
        source = dedent("""
            def f(x):
                x = x + 1
                t = 0
                while x > 0:
                    x -= 1
                    tmp = x + 1
                    t += tmp - x
                t -= 1
                return t
        """)
        spec = """
        [contract]
        requires = "old_x >= 0"
        ensures = "result == old_x"
        [proof]
        invariant = "x >= 0 and x + t == old_x + 1"
        rank = "x"
        """
        model = build(parse(source), spec)
        self.assertEqual(len(model.state), 2)
        self.assertEqual(verify(model).verdict, "PROVED")

    def test_branch_uses_guard_before_writes(self):
        fn = parse(dedent("""
            def f(x):
                y = 0
                if x < 0 and not (x == 0 or x > 0):
                    x = -x
                    y = x
                return y
        """))
        spec = """
        [contract]
        requires = "old_x == old_x"
        ensures = "(old_x < 0 and result == -old_x) or (old_x >= 0 and result == 0)"
        """
        self.assertEqual(verify(build(fn, spec)).verdict, "PROVED")

    def test_negative_integer_division_and_modulo(self):
        fn = parse("def f(x): return x // 3 + x % 3")
        spec = '[contract]\nrequires = "old_x == -4"\nensures = "result == 0"'
        self.assertEqual(verify(build(fn, spec)).verdict, "PROVED")
        report = verify(build(fn, spec.replace("== 0", "== 1")))
        self.assertTrue(report.termination)
        self.assertEqual(report.verdict, "UNKNOWN")

    def test_reject_scope_leaks_and_unsupported_specs(self):
        for before, after in [
            ("old_n >= 1", "n >= 1"), ("result ==", "total =="),
            ("total + n", "result + n"), ("n - 1", "abs(n)"),
            ("[proof]", 'assume = "old_n == 1"\n[proof]'),
            ('rank = "n - 1"', 'rank = "n > 1"'),
            ('rank = "n - 1"', ''), ("old_n >= 1", "old_n // 0 >= 1"),
        ]:
            with self.subTest(after=after), self.assertRaises(ValueError):
                build(parse(SOURCE), SPEC.replace(before, after))

    def test_snapshot_name_collision(self):
        with self.assertRaisesRegex(ValueError, "重名"):
            build(parse(SOURCE.replace("total", "old_n")), SPEC)

    def test_cli(self):
        py = str(ROOT / "tournament.py")
        for args, code, marker in [
            ([py, "--verbose"], 0, "PROVED"),
            ([py, "--spec", str(ROOT / "tournament_weak.toml")], 1, "UNKNOWN"),
            ([py, "--spec", str(ROOT / "round_up.toml")], 2, "INPUT_ERROR"),
        ]:
            p = subprocess.run([sys.executable, "-m", "proof_forge", "verify", *args],
                               capture_output=True, encoding="utf-8")
            self.assertEqual(p.returncode, code, p.stderr)
            self.assertIn(marker, p.stdout)
