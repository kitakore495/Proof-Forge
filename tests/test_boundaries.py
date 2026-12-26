import ast
import unittest
from unittest.mock import patch

from experiments.search_review import CASES
from proof_forge.boundaries import points, probe
from proof_forge.counterexample import Evidence
from proof_forge.frontend import parse
from proof_forge.pipeline import analyze


def fixture(name):
    src, target, _, changes = CASES[name]
    return src.replace(*changes[0]), f'[contract]\nrequires="old_n >= 0 and old_n <= 4095"\nensures="result == {target}"\n'


class BoundaryTests(unittest.TestCase):
    def test_combined_threshold(self):
        values = list(points([ast.parse("x = 43 + 47")], 1))
        self.assertIn((2021,), values)
        self.assertEqual(len(values), len(set(values)))

    def test_deep_replay(self):
        source, spec = fixture("rebate")
        data = analyze(source, spec)
        self.assertEqual(data["status"], "DISPROVED")
        self.assertEqual(data["search"], "boundary")
        self.assertEqual(data["evidence"]["depth"], 47)
        self.assertEqual(data["evidence"]["inputs"], (2021,))

    def test_explicit_cap(self):
        source, spec = fixture("rebate")
        data = analyze(source, spec, bound=8)
        self.assertEqual(data["status"], "UNKNOWN")
        self.assertNotIn("boundary", data)

    def test_incremental_fallback(self):
        source, spec = fixture("stamp")
        data = analyze(source, spec)
        self.assertEqual(data["status"], "DISPROVED")
        self.assertEqual(data["search"], "symbolic")
        self.assertEqual(data["evidence"]["depth"], 18)

    def test_no_false_disproof(self):
        src, spec = fixture("wrap")
        with patch("proof_forge.boundaries.replay", return_value=Evidence("MATCH")):
            self.assertEqual(analyze(src, spec)["status"], "CHECK_ERROR")

    def test_timeout_never_proves(self):
        src, spec = fixture("wrap")
        ev, stats = probe(src, spec+'[proof]\ninvariant="0 == 0"\nrank="0"', parse(src), 0)
        self.assertIsNone(ev)
        self.assertTrue(stats["timed_out"])

    def test_negative_and_two_inputs(self):
        args = list(points([ast.parse("x = 7")], 2))
        self.assertIn((-7, 0), args)
        self.assertIn((0, -7), args)
