import itertools
import json
import unittest
from unittest.mock import patch

import z3

from experiments.two_pass_review import cases, HALF, PEAK, VOTE
from proof_forge.check_cli import bounded, explain
from proof_forge.frequency import Goal, read_goal
from proof_forge.intent import decode
from proof_forge.twopass import analyze, parse
from proof_forge.wizard import draft, preview


class TwoPassTests(unittest.TestCase):
    def test_diagnostics(self):
        for name, goal, source, correct in cases():
            with self.subTest(name=name):
                info = analyze(source, goal.spec(), 8)
                if not correct:
                    self.assertEqual("DISPROVED", info["status"])
                    evidence = info["evidence"]
                    self.assertEqual(goal.expected(evidence["inputs"][0]), evidence["expected"])
                    self.assertNotEqual(evidence["actual"], evidence["expected"])
                    self.assertEqual(2*evidence["length"], evidence["depth"])
                elif name == "unreachable_fallback":
                    self.assertEqual("UNKNOWN", info["status"])
                    self.assertTrue(info["selection_proved"])
                    self.assertIn("第一轮已证", explain(info))
                else:
                    self.assertEqual("PROVED", info["status"])
                    proof = info["selected_passes"]
                    self.assertTrue(all(x == "unsat" for x in proof["checks"].values()))
                    self.assertEqual(goal, read_goal(info["proof"]))
                    self.assertIn("跨轮", explain(info))
                    if name == "length_first":
                        self.assertEqual(["n"], proof["lengths"])
                    if name == "max_by_misses":
                        self.assertTrue(any("misses" in rule and "@hits" in rule
                                            for rule in proof["relations"]))

    def test_short_lists_against_concrete_spec(self):
        goals = [HALF, Goal("threshold", 3, 5)] + [Goal(k) for k in ("first", "last", "min", "max")]
        for goal in goals:
            for length in range(0 if goal.allows_empty else 1, 5):
                for xs in itertools.product((-1, 0, 2), repeat=length):
                    ref = goal.symbolic(list(map(z3.IntVal, xs)))
                    self.assertEqual(goal.expected(xs), z3.simplify(ref).as_long())

    def test_same_selection_different_threshold(self):
        self.assertEqual("PROVED", analyze(VOTE, HALF.spec(), 0)["status"])
        other = analyze(VOTE, Goal("threshold", 2, 3).spec(), 3)
        self.assertEqual("DISPROVED", other["status"])
        self.assertTrue(other["selection_proved"])
        self.assertEqual(3, other["evidence"]["length"])

    def test_invalid_specs(self):
        for text in ['[frequency]\nselector="min"\np=1', '[frequency]\nselector="mode"',
                     HALF.spec() + "[contract]\nx=1", HALF.spec().replace("p = 1", "p = true"),
                     HALF.spec().replace("q = 2", "q = 3"), HALF.spec().replace("p = 1", "p = 2")]:
            with self.assertRaises(ValueError):
                read_goal(text)

    def test_stale_lengths_not_trusted(self):
        src = dict((k, src) for k, _, src, _ in cases())["length_first"].replace("n += 1", "n += 2")
        info = analyze(src, HALF.spec(), 2)
        self.assertEqual("DISPROVED", info["status"])

    def test_invalid_programs_never_replayed(self):
        for src in [VOTE.replace("candidate = 0", "candidate = xs[0]"),
                    VOTE.replace("hits = 0", "xs = 0"),
                    VOTE.replace("hits = 0", "xs[0] = 0"),
                    VOTE.replace("hits = 0", "hits = x"),
                    VOTE.replace("hits = 0", "hits = 0; len = 7"),
                    VOTE.replace("len(xs)", "len([1])"),
                    VOTE.replace("hits = 0", "hits = 0; print(xs)"),
                    VOTE.replace("hits = 0", "hits = 0; x = 0"),
                    VOTE.replace("for x in xs:", "for x in reversed(xs):"),
                    VOTE.replace("hits += 1", "hits = xs[0]"),
                    VOTE.replace("hits += 1", "break"),
                    VOTE.replace("hits += 1", "return candidate"),
                    VOTE.replace("if x == candidate:\n            hits", "if x == candidate:\n            xs.append(x)\n            hits")]:
            with self.subTest(src=src), self.assertRaises(ValueError):
                parse(src, HALF)

    def test_unconfirmed_witness(self):
        with patch("proof_forge.twopass._native", return_value=73):
            result = analyze(PEAK, Goal("min").spec(), 3)
        self.assertEqual("CHECK_ERROR", result["status"])
        self.assertNotIn("evidence", result)

    def test_bound_applies_to_both_passes(self):
        src = VOTE.replace("balance -= 1", "balance += 1")
        info = analyze(src, HALF.spec(), 2)
        self.assertEqual("UNKNOWN", info["status"])
        self.assertNotIn("selection_proved", info)
        self.assertIn("第一轮未能", explain(info))

    def test_goal_review(self):
        goal, examples = decode(json.dumps({"kind": "majority", "examples": [[[3, 3, 1], 3]]}))
        name, desc, spec, samples, oracle = draft(VOTE, goal)
        self.assertEqual(HALF, read_goal(spec))
        self.assertIn("样例一致", preview(name, desc, samples, oracle, examples))
        with self.assertRaises(ValueError):
            preview(name, desc, samples, oracle, ["[3,1]=3"])
        self.assertEqual(2, draft(PEAK, "最大值出现次数")[-1]([5, 3, 5]))

    def test_worker(self):
        job = dict(source=VOTE, spec=HALF.spec(), bound=None, budget_ms=15000,
                   candidates=None, deepseek=False)
        result = bounded(job)
        self.assertEqual("PROVED", result["status"])
        self.assertEqual(0, result["api_calls"])
        self.assertEqual("INPUT_ERROR", bounded({**job, "candidates": "{}"})["status"])
