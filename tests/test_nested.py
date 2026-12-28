import json
import unittest
from unittest.mock import patch

from experiments.coordinate_review import CASES, SPEC, digest, proposal, source
from experiments.nested_review import GOALS, variants
from experiments.interval_review import example
from proof_forge import nested
from proof_forge.check_cli import bounded, explain
from proof_forge.positions import analyze

_, SRC, GOAL = list(variants("find_pair"))[1]


class NestedTests(unittest.TestCase):
    def test_shared_contract(self):
        for name in GOALS:
            for mode, src, spec in variants(name):
                with self.subTest(name=name, mode=mode):
                    self.assertEqual(spec, example(name)[1])
                    row = analyze(src, spec, 0)
                    self.assertEqual(row["status"], "PROVED", row)
                    self.assertEqual(bool(row.get("nested")), mode != "map")
                    self.assertIn("终止", explain(row))

    def test_projected(self):
        for case in CASES:
            with self.subTest(case=case):
                result = analyze(source(case), SPEC, 0)
                self.assertEqual(result["status"], "PROVED", result)
                self.assertEqual(result["checks"]["direct"], "sat")

    def test_unsafe_bounds(self):
        for bad in ("a-1", "len(xs)+1"):
            src = SRC.replace("a+1", bad) if bad == "a-1" else SRC.replace("len(xs)", bad)
            with patch("proof_forge.position_replay.native", side_effect=AssertionError):
                r = analyze(src, GOAL, 4)
                self.assertEqual(r["status"], "UNKNOWN", r)
                self.assertEqual(r["checks"]["bounds"], "sat")
                self.assertNotIn("evidence", r)

    def test_mutants(self):
        for name in GOALS:
            _, src, spec = list(variants(name))[1]
            short = src.replace("len(xs)", "len(xs)-1")
            with self.subTest(name=name):
                r = analyze(short, spec, 4)
                self.assertEqual(r["status"], "DISPROVED", r)
                self.assertEqual(r["evidence"]["status"], "REPLAYED")
                self.assertIn("已重放", explain(r))
        for orig, changed in [("a+1", "a"), ("[a, b]", "[b, a]"), ("x +", "x -")]:
            r = analyze(SRC.replace(orig, changed), GOAL, 3)
            self.assertEqual(r["status"], "DISPROVED", r)

    def test_unknown_no_fabricated_witness(self):
        with patch.object(nested, "solve", return_value="unknown"):
            self.assertEqual(analyze(SRC, GOAL, 0)["status"], "UNKNOWN")
        r = analyze(SRC.replace("a+1", "a+2"), GOAL, 1)
        self.assertEqual(r["status"], "UNKNOWN")
        self.assertNotIn("evidence", r)

    def test_replay_disagreement(self):
        with patch("proof_forge.position_replay.native", return_value=True):
            r = analyze(SRC.replace("a+1", "a"), GOAL, 2)
            self.assertEqual(r["status"], "CHECK_ERROR")

    def test_reject_mutation_and_shadowing(self):
        for old, new in [
                ("a+1,", "a+1, 2,"), ("a+1", "target"), ("a, x", "a, a"),
                ("for b", "for a"), ("for b", "xs[0] = 1\n        for b"),
                ("decision", "range"), ("a, x", "a, len"), ("for b", "for target"),
                ("xs[b]", "xs[target]"), ("xs[b]", "xs.pop()"), ("return []", "return None"),
                ("enumerate(xs)", "enumerate(xs,1)"), ("xs[b]", "xs[x]")]:
            with self.subTest(change=new), self.assertRaises(ValueError):
                nested.parse(SRC.replace(old, new), GOAL)

    def test_coordinate_hint_trust_boundary(self):
        model = nested.Model(nested.parse(source("start_gap"), SPEC))
        self.assertEqual(nested.solve(model.coverage([("i", "j-i")])), "unsat")
        self.assertEqual(nested.solve(model.coverage([("i", "j")])), "sat")
        with self.assertRaises(ValueError):
            model.coverage([("i", "open('x')")])
        with self.assertRaises(ValueError):
            proposal("origin", {"digest": digest("stride"), "content": "{}"})

    def test_recheck(self):
        src, spec = example("pair_distance")
        job = dict(source=src, spec=spec, bound=0, deepseek=False, candidates=None, budget_ms=10000)
        r = bounded(job)
        self.assertEqual(r["status"], "PROVED")
        self.assertEqual(bounded(dict(job, recheck=json.dumps(r)))["replay_kind"], "target")
        r["proof"] = spec.replace(">=", "<=")
        self.assertEqual(bounded(dict(job, recheck=json.dumps(r)))["status"], "INPUT_ERROR")
