from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch

from experiments.reuse_review import compare, pilot
from proof_forge.check_cli import bounded, explain
from proof_forge.composition import compose
from proof_forge.frontend import parse
from proof_forge.sequence import analyze_scan, parse_scan


def example(name):
    path = Path(__file__).resolve().parents[1] / "examples" / name
    return tuple(path.with_suffix(ext).read_text() for ext in (".py", ".toml"))


class WorkerTests(unittest.TestCase):
    def test_crash_code_without_private_output(self):
        with patch("proof_forge.check_cli.subprocess.run") as run:
            run.return_value.returncode = -11
            run.return_value.stderr = b"private"
            data = bounded(dict(deepseek=False, budget_ms=1000))
        self.assertEqual(data["status"], "CHECK_ERROR")
        self.assertEqual(data["worker_exit_code"], -11)
        self.assertNotIn("private", str(data))


class EnvelopeTests(unittest.TestCase):
    def test_two_families(self):
        for name in ("clipped_tail", "split_choice"):
            src, spec = example(name)
            with patch("proof_forge.relations.prune", return_value=[]):
                self.assertEqual(analyze_scan(src, spec, 0)["status"], "UNKNOWN")
            with patch("proof_forge.provider.request", side_effect=AssertionError):
                data = analyze_scan(src, spec, 0, deepseek=True)
            self.assertEqual(data["method"], "envelope")
            self.assertIn("前缀极值", explain(data))
            self.assertEqual(analyze_scan(src, data["proof"], 0)["method"], "supplied")

    def test_renaming_and_order(self):
        src, spec = example("split_choice")
        src = src.replace("take", "R0").replace("skip", "prev").replace(
            "max(R0, prev)", "max(prev, R0)")
        self.assertEqual(analyze_scan(src, spec, 0)["method"], "envelope")

    def test_replay_wrong_answers(self):
        for name, a, b in [("split_choice", "return max", "return min"),
                           ("split_choice", "skip + x", "take + x"),
                           ("clipped_tail", "nums[0]", "0"),
                           ("clipped_tail", "max(0,", "min(0,")]:
            src, spec = example(name)
            proof = analyze_scan(src, spec, 0)["proof"]
            data = analyze_scan(src.replace(a, b), proof, 5)
            self.assertEqual(data["status"], "DISPROVED")
            self.assertNotEqual(data["evidence"]["actual"], data["evidence"]["expected"])

    def test_return_restrictions(self):
        src, _ = example("split_choice")
        for bad in [src.replace("rob", "max"), src.replace("take", "max"),
                    src.replace("return max", "return sum"),
                    src.replace("return max(take, skip)", "return max(take, skip, 0)"),
                    src.replace("return max(take, skip)", "return max(take, key=skip)")]:
            with self.assertRaises(ValueError):
                parse_scan(bad, "gap1")

    def test_minimum_return(self):
        src = ("def scan(xs):\n    a,b=0,0\n    for x in xs:\n"
               "        a,b=a+x,b+x\n    return min(a,b)\n")
        self.assertEqual(analyze_scan(src, '[sequence]\ngoal="sum"', 0)["status"], "PROVED")

    def test_unknown_proposals_do_not_prove(self):
        src, spec = example("clipped_tail")
        with patch("proof_forge.relations.prune", return_value=["R0 == R1"]):
            self.assertEqual(analyze_scan(src, spec, 0)["status"], "UNKNOWN")


class ReuseTests(unittest.TestCase):
    def test_pair(self):
        data = compare(*next(pilot()))
        self.assertEqual(data["outcome"], "exhausted")
        self.assertEqual(data["medians"]["all"]["attempts"], 0)
        self.assertGreater(data["medians"]["core"]["attempts"], 0)

    def test_reject_mismatch(self):
        group, t, arm, seed, old, pool = next(pilot())
        with self.assertRaises(ValueError):
            compare(group, t, arm, seed, old, pool[::-1])
        stale = deepcopy(old["samples"])
        stale[0]["values"] = {}
        with self.assertRaises(ValueError):
            compose(parse(t.source), t.spec, seed, pool, lambda: 1000, reuse=stale)

    def test_no_stale_unsat(self):
        job = next(job for job in pilot() if job[1].number == "cycle")
        self.assertEqual(compare(*job)["outcome"], "minimum")
