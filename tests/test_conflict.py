from copy import deepcopy
import unittest
from unittest.mock import patch

import z3

from experiments.conflict_review import ANSWERS, CASES, ROOT, requests, rows, score, tasks
from proof_forge.composition import Space, observations, replay_bound
from proof_forge.frontend import parse
from proof_forge.notebook import render
from proof_forge.pipeline import analyze
from proof_forge.recheck import integer_report
from proof_forge.synthesis import attempt


class ConflictTests(unittest.TestCase):
    def setUp(self):
        self.t = next(tasks())
        self.fn = parse(self.t.source)
        self.log = rows(CASES)[0]["trace"]
        self.seed = attempt(self.fn, self.t.spec, self.log["base"], self.log["rank"], 1000)

    def check(self, trace):
        replay_bound(self.fn, self.t.spec, trace, len(trace["pool"]), 1000)

    def test_two_distinct_cores(self):
        self.check(self.log)
        # Initialization alone can replace the retained transition here.
        self.log["conflict"]["indices"] = [0, 1]
        self.check(self.log)
        del self.log["conflict"]
        self.check(self.log)  # v4.0 compatibility

    def test_tampering(self):
        for ids, escapes in [([0], [[]]), ([0, 2], [[], []]), ([0, 2], [[], [True]]),
                             ([0, 2], [[], [3, 3]]), ([0, 2], [[3], []]),
                             ([0, 1, 2], [[], [3], [3]]), ([0, 0], [[], []]),
                             ([False, 2], [[], [3]]), ([0, 3], [[], [3]])]:
            with self.subTest(ids=ids, escapes=escapes), self.assertRaises(ValueError):
                self.check(dict(self.log, conflict=dict(indices=ids, escapes=escapes)))

    def test_three_way_conflict(self):
        space = Space(self.seed.model, self.log["pool"][:2])
        x, y = space.switches
        space.cuts = [x, z3.Implies(x, y), z3.Not(y), x]
        core = space.conflict(lambda: 1000)
        self.assertEqual(core["indices"], [1, 2, 3])
        space.check_conflict(core, 1000)
        with patch.object(z3.Solver, "check", return_value=z3.unknown):
            self.assertIsNone(space.conflict(lambda: 1000))
            with self.assertRaises(ValueError):
                space.check_conflict(core, 1000)

    def test_initial_and_successor_display(self):
        data = observations(self.seed.model, self.log, [1, 2])
        self.assertEqual(data[0]["before"]["n"], data[0]["inputs"]["old_n"])
        self.assertEqual(data[1]["after"]["n"], data[1]["before"]["n"] - 1)

    def test_report(self):
        report = dict(status="UNKNOWN", composition=deepcopy(self.log))
        result = integer_report(self.t.source, self.t.spec, report, 1000)
        self.assertEqual(result["conflict_size"], 2)
        report["composition"]["pool"][0]["text"] = "<script>1</script>"
        html = render(report, "")
        self.assertIn("不可删", html)
        self.assertNotIn("<script>", html)

    def test_prompt_boundary(self):
        with patch("proof_forge.provider.configured_key", return_value="test"), \
                patch("proof_forge.provider.request", side_effect=OSError) as request:
            analyze("# private\n" + self.t.source, self.t.spec, bound=0, deepseek=True)
            msg = request.call_args.args[0]
            self.assertIn("No subset", msg)
            self.assertNotIn("private", msg)
            request.reset_mock()
            spec = self.t.spec + '[proof]\ninvariant = "n >= 0 # private"\nrank = "n"'
            analyze(self.t.source, spec, bound=0, deepseek=True)
            self.assertNotIn("No subset", request.call_args.args[0])
            self.assertNotIn("private", request.call_args.args[0])

    def test_offline_pilot(self):
        for extra, path in [(False, ANSWERS), (True, ROOT / "conflict_followup.jsonl")]:
            records = iter(rows(path))
            wins = []
            for i, (task, row) in enumerate(zip(tasks(), rows(CASES), strict=True)):
                if "trace" not in row:
                    continue
                for arm, text, seed in requests(task, row, i, extra):
                    item = next(records)
                    self.assertEqual((task.key, arm), (item["key"], item["arm"]))
                    result = score(task, seed, row["trace"], item["answer"])
                    if task.number == "pipeline":
                        self.assertEqual(result, ("exhausted", "sat", "unsat"))
                    if result[0] == "PROVED":
                        wins.append(task.number)
            self.assertEqual(list(records), [])
            self.assertEqual(wins, ["cycle"] if extra else ["cycle", "cycle", "coupon", "coupon"])
