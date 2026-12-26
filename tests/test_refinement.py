import itertools
import unittest
from unittest.mock import patch

from experiments.refinement_review import FALLBACK, HALF, PIVOT, SPEC, controls, reset
from proof_forge.check_cli import bounded, explain
from proof_forge.counterexample import _native
from proof_forge.first_match import analyze
from proof_forge.twopass import analyze as two


class RefinementTests(unittest.TestCase):
    def test_controls(self):
        for verify, name, source, spec, expected in controls():
            with self.subTest(name=name):
                info = verify(source, spec, 4)
                self.assertEqual(expected, info["status"])
                if expected == "PROVED":
                    self.assertEqual("PROVED", verify(source, spec, 0)["status"])
                    self.assertTrue(info["termination"])
                    if name == "guarded_max":
                        self.assertIn("membership", info["selected_passes"])
                    if name == "cached_first":
                        self.assertIn("saved", info["selected_passes"]["membership"]["tracked"])
                elif expected == "UNKNOWN":
                    self.assertNotIn("evidence", info)
                    self.assertIn("仅补充首轮标量", explain(info))
                else:
                    self.assertNotEqual(info["evidence"]["actual"], info["evidence"]["expected"])

    def test_pair_is_not_an_input_counterexample(self):
        result = two(FALLBACK, HALF.spec(), 4)
        self.assertNotIn("evidence", result)
        proof = result["selected_passes"]
        self.assertEqual(0, proof["exit_model"]["@hits"])
        pair = proof["pair_search"]
        self.assertEqual("witness", pair["status"])
        self.assertEqual(pair["actual"], pair["expected"])
        self.assertNotEqual(pair["hypothetical_result"], pair["expected"][1])
        self.assertEqual(pair["length"], len(pair["other_input"]))
        self.assertEqual(pair["length"], len(pair["reachable_input"]))
        key = pair["shared_cut"][proof["key"]]
        self.assertIn(key, pair["reachable_input"])
        self.assertNotIn(key, pair["other_input"])
        for x in set(pair["other_input"]):
            score = 2 * pair["other_input"].count(x) - pair["length"]
            self.assertLessEqual(score, -pair["shared_cut"][proof["weight"]])

    def test_constant_and_sentinel(self):
        proof = two(reset(-1), HALF.spec(), 0)["selected_passes"]
        self.assertEqual("sat", proof["refinements"][0]["checks"]["step"])
        self.assertEqual(-1, proof["membership"]["exception"])
        self.assertNotIn("pair_search", proof)
        info = two(reset(2), HALF.spec(), 1)
        self.assertEqual("UNKNOWN", info["status"])
        self.assertNotIn("evidence", info)

    def test_replay_mismatch(self):
        with patch("proof_forge.first_match._native", return_value=123):
            info = analyze(PIVOT.replace("return i", "return i + 1"), SPEC, 2)
        self.assertEqual("CHECK_ERROR", info["status"])
        self.assertNotIn("evidence", info)

    def test_invalid_copy_chain_is_pruned(self):
        source = reset(2).replace("candidate = 2", "candidate = saved").replace(
            "for x in xs:", "saved = 0\n    for x in xs:\n        if balance == 0:\n"
            "            saved = x\n        else:\n            saved = 2", 1)
        self.assertEqual("DISPROVED", two(source, HALF.spec(), 4)["status"])

    def test_no_false_proof_at_bound_zero(self):
        info = analyze(PIVOT.replace("return i", "return 1"), SPEC, 0)
        self.assertEqual("UNKNOWN", info["status"])
        self.assertEqual("hit", info["failed"])

    def test_small_lists(self):
        scope = {}
        exec(PIVOT, scope)
        for n in range(6):
            for xs in itertools.product([-1, 0, 2], repeat=n):
                expected = next((i for i in range(n) if sum(xs[:i]) == sum(xs[i+1:])), -1)
                self.assertEqual(expected, scope["pivotIndex"](list(xs)))
        self.assertEqual(0, _native(PIVOT, "pivotIndex", ([4, -2, 0, 2],)))

    def test_reject_outside_subset(self):
        for source in [
            PIVOT.replace("pivotIndex", "sum"),
            PIVOT.replace("left = 0", "sum = 0"),
            PIVOT.replace("enumerate(nums)", "enumerate(nums, 1)"),
            PIVOT.replace("i, x", "i, i"),
            PIVOT.replace("left += x", "nums[0] = x"),
            PIVOT.replace("left += x", "break"),
            PIVOT.replace("return -1", "return i"),
            PIVOT.replace("sum(nums)", "sum(nums, 1)"),
            PIVOT.replace("return i", "return print(i)"),
        ]:
            with self.subTest(source=source), self.assertRaises(ValueError):
                analyze(source, SPEC, 3)
        for spec in [SPEC + "\nextra=1", SPEC.replace("left", "foo"), SPEC.replace("left", "sum([])")]:
            with self.assertRaises(ValueError):
                analyze(PIVOT, spec, 3)

    def test_worker(self):
        job = dict(source=PIVOT, spec=SPEC, bound=None, budget_ms=15000,
                   candidates=None, deepseek=False)
        info = bounded(job)
        self.assertEqual("PROVED", info["status"])
        self.assertIn("没有更早", explain(info))
        self.assertEqual("INPUT_ERROR", bounded({**job, "deepseek": True})["status"])
        self.assertEqual("PROVED", analyze(PIVOT, info["proof"], 0)["status"])
