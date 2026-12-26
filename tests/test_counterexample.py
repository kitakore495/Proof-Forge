import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from proof_forge.core import verify
from proof_forge.counterexample import diagnose, find, replay
from proof_forge.frontend import Unsupported, parse
from proof_forge.symbolic import build

ROOT = Path(__file__).resolve().parents[1] / "examples"
BUG = (ROOT / "tournament_bug.py").read_text()
GOOD = (ROOT / "tournament.py").read_text()
SPEC = (ROOT / "tournament.toml").read_text()
WEAK = (ROOT / "tournament_weak.toml").read_text()


def check(source=BUG, spec=SPEC, **kw):
    fn = parse(source)
    model = build(fn, spec)
    return diagnose(source, spec, fn, model, verify(model), **kw)


class CounterexampleTests(unittest.TestCase):
    def test_shortest_exit(self):
        e = check()
        self.assertEqual((e.status, e.inputs, e.depth), ("VIOLATION", (3,), 1))
        self.assertEqual((e.actual, e.expected), (1, 2))

    def test_replay_six(self):
        e = check(inputs=(6,))
        self.assertEqual((e.actual, e.expected), (4, 5))
        self.assertEqual([s["n"] for s in e.states], [6, 3, 1])

    def test_depth_boundary_and_restricted_precondition(self):
        spec = SPEC.replace("old_n >= 1", "old_n == 6")
        self.assertEqual(check(spec=spec, bound=1).status, "NO_WITNESS")
        self.assertEqual(check(spec=spec, bound=2).inputs, (6,))

    def test_search_ignores_false_invariant(self):
        spec = SPEC.replace("n >= 1 and total + n == old_n", "0 == 1")
        self.assertEqual(check(spec=spec).status, "VIOLATION")

    def test_unreachable_exit(self):
        self.assertEqual(check(GOOD, WEAK).status, "NO_WITNESS")

    def test_zero_step_bug(self):
        e = check(GOOD.replace("return total", "return total + 1"), bound=0)
        self.assertEqual((e.inputs, e.depth, e.status), ((1,), 0, "VIOLATION"))

    def test_straight_line_multiple_args(self):
        e = check("def f(x,y): return x-y",
                  '[contract]\nrequires="old_x == 1 and old_y == 2"\nensures="result > 0"')
        self.assertEqual((e.status, e.actual, e.expected), ("VIOLATION", -1, None))

    def test_branch_and_bad_post(self):
        source = (ROOT / "batches.py").read_text().replace("count += 1", "count += 2")
        spec = (ROOT / "batches.toml").read_text()
        self.assertEqual(check(source, spec).status, "VIOLATION")

    def test_skips_unneeded_search(self):
        with patch("proof_forge.counterexample.find") as search:
            self.assertIsNone(check(GOOD))
            self.assertIsNone(check(GOOD, SPEC.replace('rank = "n - 1"', 'rank = "0"')))
            self.assertIsNone(check(BUG, SPEC.replace("old_n >= 1", "0 == 1")))
            search.assert_not_called()

    def test_replay_match_not_a_proof(self):
        self.assertEqual(check(inputs=(4,)).status, "MATCH")

    def test_bad_input_does_not_execute(self):
        with patch("proof_forge.counterexample._native") as native:
            self.assertEqual(check(inputs=(0,)).status, "OUTSIDE_DOMAIN")
            with self.assertRaises(Unsupported):
                replay("def f(n): return print(n)", SPEC, (1,), 1)
            with self.assertRaises(ValueError):
                check(inputs=())
            native.assert_not_called()

    def test_model_disagreement(self):
        with patch("proof_forge.counterexample._native", return_value=77):
            self.assertEqual(check().status, "MODEL_MISMATCH")
        self.assertEqual(replay(BUG, SPEC, (6,), 2, depth=1).status, "MODEL_MISMATCH")

    def test_timeout_paths(self):
        with patch("proof_forge.counterexample._native",
                   side_effect=subprocess.TimeoutExpired("python", 2)):
            self.assertEqual(check().status, "REPLAY_TIMEOUT")
        self.assertEqual(check(inputs=(6,), bound=1).status, "REPLAY_LIMIT")
        model = build(parse(BUG), SPEC)
        with patch("proof_forge.counterexample.monotonic", side_effect=[0, 2]):
            self.assertEqual(find(model, ("n",), 8, 50).status, "SEARCH_TIMEOUT")

    def test_cli(self):
        for extra, code, marker in [([], 3, "DISPROVED"), (["--bound", "0"], 1, "NO_WITNESS"),
                                    (["--proof-only"], 1, "UNKNOWN"),
                                    (["--replay", "6"], 3, "规约期望： 5"),
                                    (["--replay", "0"], 2, "OUTSIDE_DOMAIN")]:
            cmd = [sys.executable, "-m", "proof_forge", "verify", str(ROOT / "tournament_bug.py"),
                   "--spec", str(ROOT / "tournament.toml"), *extra]
            result = subprocess.run(cmd, capture_output=True, encoding="utf-8")
            self.assertEqual(result.returncode, code, result.stderr)
            self.assertIn(marker, result.stdout)
