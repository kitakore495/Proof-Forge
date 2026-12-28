import json
import unittest
from unittest.mock import patch

import z3

from experiments.position_review import development, example, fixed, mutations
from proof_forge.check_cli import bounded, explain
from proof_forge.position_ir import parse
from proof_forge.position_replay import concrete, matches
from proof_forge.positions import analyze


class PositionTests(unittest.TestCase):
    def test_fixed(self):
        t = next(t for t in fixed() if t.number == "1")
        result = analyze(t.source, t.spec, 0)
        self.assertEqual(result["policy"], "any")
        self.assertEqual(result["status"], "PROVED")
        self.assertEqual(set(result["steps"][0]["checks"]), {"init", "hit", "preserve", "no_miss"})

    def test_development(self):
        for task in development():
            with self.subTest(task=task.key):
                r = analyze(task.source, task.spec, 0)
                self.assertEqual(r["status"], "PROVED", r)
                self.assertEqual(r["policy"], {"recent_event": "last", "spaced_event": "first"}
                                 .get(task.number, "any"))
                if r["policy"] != "any":
                    self.assertTrue(r["steps"][0]["local"]["probes"][0]["excluded_by_order"])
                    self.assertNotIn("evidence", r)
                self.assertIn("终止", explain(r))

    def test_real_errors(self):
        for task in mutations():
            with self.subTest(task=task.family):
                r = analyze(task.source, task.spec, 5)
                self.assertEqual(r["status"], "DISPROVED", r)
                self.assertIn("已重放", explain(r))
                e = r["evidence"]
                self.assertEqual(e["status"], "REPLAYED")
                self.assertNotIn("proof", r)
                if type(e["actual"]) is list:
                    self.assertNotIn(e["actual"], e["valid_pairs"])
                    self.assertTrue(e["actual"] or e["valid_pairs"])
                else:
                    self.assertNotEqual(e["actual"], e["expected"])

    def test_bounded_search_cannot_disprove_unreachable_states(self):
        src, spec = example("recent_event")
        # A constant index loses provenance, but membership alone is sufficient.
        src = src.replace(" and tick - last[code] <= window", "").replace("= tick", "= 0")
        spec = spec.replace(" and j - i <= window", "")
        r = analyze(src, spec, 4)
        self.assertEqual(r["status"], "UNKNOWN")
        self.assertNotIn("evidence", r)
        self.assertIn("未确认", explain(r))

    def test_short_bound(self):
        task = next(t for t in mutations() if t.family == "last[code] = tick")
        r = analyze(task.source, task.spec, 3)
        self.assertEqual(r["status"], "UNKNOWN")
        self.assertTrue(r["steps"][0]["order_insufficient"])
        self.assertNotIn("evidence", r)
        self.assertEqual(analyze(task.source, task.spec, 4)["status"], "DISPROVED")

    def test_machine_disagreement(self):
        t = next(mutations())
        with patch("proof_forge.position_replay.native", return_value=False):
            self.assertEqual(analyze(t.source, t.spec, 4)["status"], "CHECK_ERROR")
        with patch("proof_forge.position_replay.native", side_effect=OSError):
            self.assertEqual(analyze(t.source, t.spec, 4)["status"], "CHECK_ERROR")

    def test_unresolved_solver(self):
        with patch.object(z3.Solver, "check", return_value=z3.unknown):
            r = analyze(*example("find_pair"), 2)
        self.assertEqual(r["status"], "UNKNOWN")
        self.assertTrue(r["search_inconclusive"])

    def test_same_index(self):
        src, spec = example("gap_exists")
        scan = parse(src, spec)
        self.assertEqual(matches(scan, [2], {"delta": 0}), [[0, 0]])
        self.assertEqual(concrete(scan, [], {"delta": 0}), (False, 0))
        self.assertEqual(analyze(src, spec.replace("true", "false"), 1)["status"], "DISPROVED")

    def test_multiple_answers(self):
        scan = parse(*example("find_pair"))
        self.assertEqual(matches(scan, [1, 1, 1], {"target": 2}), [[0, 1], [0, 2], [1, 2]])
        self.assertEqual(concrete(scan, [1, 1, 1], {"target": 2}), ([0, 1], 2))

    def test_reject_unsupported(self):
        src, spec = example("find_pair")
        for old, new in [("twoSum", "enumerate"), ("i, x", "i, i"), ("x in seen", "x not in seen"),
                         ("[seen[target - x]", "[seen[x]"), ("= {}", "= {1: 0}"),
                         ("enumerate(nums)", "enumerate(nums, 1)"), ("return []", "return [0, 0]"),
                         ("seen[x] = i", "nums[x] = i"), ("seen[x] = i", "seen[x] = int(x)"),
                         ("seen[x] = i", "if i not in seen:\n            seen[x] = i"),
                         ("target - x in seen", "seen[x] > 0 and target - x in seen")]:
            with self.subTest(new=new), self.assertRaises(ValueError):
                parse(src.replace(old, new), spec)
        for suffix in ('allow_same=true', 'extra=0', 'allow_same=1'):
            with self.assertRaises(ValueError):
                parse(src, spec+"\n"+suffix)
        with self.assertRaises(ValueError):
            parse(src.replace("target", "left"), spec)

    def test_cli_and_archive(self):
        src, spec = example("recent_event")
        job = dict(source=src, spec=spec, bound=0, deepseek=False, candidates=None, budget_ms=10000)
        r = bounded(job)
        self.assertEqual(r["status"], "PROVED")
        ok = bounded(dict(job, recheck=json.dumps(r)))
        self.assertEqual(ok["replay_kind"], "target")
        self.assertIn("归档目标", explain(ok))
        r["proof"] = spec.replace("<=", "<")
        self.assertEqual(bounded(dict(job, recheck=json.dumps(r)))["status"], "INPUT_ERROR")
        self.assertEqual(bounded(dict(job, deepseek=True))["status"], "INPUT_ERROR")
