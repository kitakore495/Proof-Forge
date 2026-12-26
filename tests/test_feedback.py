import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import z3

from proof_forge.core import Check, Report, verify
from proof_forge.feedback import Session, describe
from proof_forge.frontend import parse
from proof_forge.symbolic import build
from proof_forge.synthesis import contract_only, infer, offline


ROOT = Path(__file__).resolve().parents[1] / "examples"


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


FN = parse(read("batches.py"))
SPEC = contract_only(read("batches.toml"))
RETRIES = read("batches_retries.json")


class FeedbackTests(unittest.TestCase):
    def test_initial_sample_from_entry(self):
        model = build(FN, SPEC + '[proof]\ninvariant="count > 0"\nrank="n"')
        failure = describe(model, verify(model))[0]
        self.assertEqual(failure["obligation"], "init")
        self.assertEqual(failure["before"], {"count": 0, "n": failure["inputs"]["old_n"]})

    def test_preservation_pair(self):
        model = build(FN, SPEC + '[proof]\ninvariant="count == 0"\nrank="n"')
        event = next(x for x in describe(model, verify(model)) if x["obligation"] == "preserve")
        self.assertEqual(event["before"]["count"], 0)
        self.assertEqual(event["after"]["count"], 1)
        self.assertEqual(event["after"]["n"], max(0, event["before"]["n"] - 3))

    def test_rank_transition(self):
        model = build(FN, SPEC + '[proof]\ninvariant="n >= 0"\nrank="-n"')
        events = {x["obligation"]: x for x in describe(model, verify(model))}
        self.assertLess(events["lower_bound"]["rank_before"], 0)
        self.assertGreater(events["decrease"]["rank_after"], events["decrease"]["rank_before"])

    def test_timeout_is_not_a_sample(self):
        model = build(FN, read("batches.toml"))
        fake = Report(Check("sat"), {"exit": Check("timeout", "timeout")})
        self.assertNotIn("before", describe(model, fake)[0])

    def test_offline_equivalence(self):
        plain, cached = Session(), Session(reuse=True)
        for session in (plain, cached):
            result, _ = offline(FN, SPEC, RETRIES, session=session)
            self.assertEqual(result.report.verdict, "PROVED")
        self.assertEqual(plain.calls, 25)
        self.assertEqual(cached.calls + cached.hits, plain.calls)
        self.assertGreaterEqual(cached.hits, 2)
        self.assertEqual([r["verdict"] for r in plain.rounds],
                         [r["verdict"] for r in cached.rounds])
        self.assertEqual(cached.rounds[1]["failures"][0]["reused_from"], 1)
        with self.assertRaises(ValueError):
            offline(FN, SPEC, RETRIES, session=cached)

    def test_excluded_state_cannot_refute_repaired_candidate(self):
        s = Session(reuse=True)
        s.samples.append((1, {"x": 0}))
        x = z3.Int("x")
        check = s.solve(z3.Not(z3.Implies(x > 0, x != 0)), 1000)
        self.assertEqual(check.status, "unsat")
        self.assertEqual(s.hits, 0)

    def test_equivalent_specs(self):
        n, r = z3.Ints("n r")
        for k in (2, 3, 5, 7, 11):
            s = z3.Solver()
            s.add(n >= 0, z3.Xor(r == (n + k - 1) / k,
                                 z3.And(k * r >= n, k * (r - 1) < n)))
            self.assertEqual(s.check(), z3.unsat)

    def test_lift_ignores_reference_answer(self):
        result, _ = infer(FN, read("batches_bounds.toml"), lift=True)
        self.assertEqual(result.report.verdict, "UNKNOWN")
        explicit, _ = infer(FN, SPEC, lift=True)
        self.assertEqual(explicit.report.verdict, "PROVED")
        self.assertEqual(verify(build(FN, explicit.text)).verdict, "PROVED")

    def test_recover_keeps_original_goal(self):
        import tomllib
        original = read("batches_bounds.toml")
        result, log = infer(FN, original, recover_div=True)
        self.assertIn("已证等价", log[0])
        self.assertEqual(result.report.verdict, "PROVED")
        self.assertEqual(tomllib.loads(result.text)["contract"], tomllib.loads(original)["contract"])

    def test_wrong_or_incomplete_goal_never_substituted(self):
        # A lower bound alone has many possible results, so equivalence must fail.
        incomplete = read("batches_bounds.toml").replace(" and 3 * (result - 1) < old_n", "")
        result, log = infer(FN, incomplete, recover_div=True)
        self.assertIn("未恢复", log[0])
        self.assertNotIn("//", result.invariant)

    def test_contract_recovery_does_not_prove_bug(self):
        broken = parse(read("batches.py").replace("count += 1", "count += 2"))
        result, log = infer(broken, read("batches_bounds.toml"), recover_div=True)
        self.assertIn("已证等价", log[0])
        self.assertEqual(result.report.verdict, "UNKNOWN")

    def test_renamed_variables(self):
        fn = parse(read("batches.py").replace("count", "served"))
        result, _ = infer(fn, SPEC, lift=True)
        self.assertIn("served", result.invariant)
        self.assertEqual(result.report.verdict, "PROVED")

    def test_cli_json(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "feedback.json"
            cmd = [sys.executable, "-m", "proof_forge", "verify", ROOT / "batches.py",
                   "--candidates", ROOT / "batches_retries.json", "--reuse-failures",
                   "--feedback", output]
            p = subprocess.run(cmd, capture_output=True, encoding="utf-8")
            self.assertEqual(p.returncode, 0, p.stderr)
            payload = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(payload["proof_verdict"], "PROVED")
            self.assertEqual(len(payload["offline_rounds"]), 5)
            self.assertGreaterEqual(payload["offline_vc_hits"], 2)
            self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 2)
