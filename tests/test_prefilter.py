from dataclasses import replace
import unittest

import z3

from experiments.branch_cases import cases
from experiments.screen_followup import results
from experiments.screen_review import programs, review, ROOT, read, BUDGET
from proof_forge.check_cli import explain
from proof_forge.core import Loop, verify
from proof_forge.first_match import analyze
from proof_forge.prefilter import Filter


class PrefilterTests(unittest.TestCase):
    def setUp(self):
        n, i = z3.Ints("old_n i")
        self.loop = Loop((n,), (i,), n >= 0, (n,), i > 0, (i-1,), i == 0, i >= 0, i)
        self.i = i

    def bank(self, name, **changes):
        loop = replace(self.loop, **changes)
        bank = Filter(loop)
        bank.add(loop, name, verify(loop).checks[name].assignment)
        return bank

    def test_initial_and_exit(self):
        init = self.bank("init", invariant=self.i > 0)
        self.assertEqual(init.reject("i > 0"), 0)
        self.assertIsNone(init.reject("i >= 0"))
        end = self.bank("exit", invariant=self.i >= -1)
        self.assertEqual(end.reject("i >= -1"), 0)
        self.assertIsNone(end.reject("i >= 0"))
        self.assertIsNone(end.reject("i // 0 == 0"))
        self.assertIsNone(end.reject("unknown()"))

    def test_transition_implication(self):
        bank = self.bank("preserve", step=(self.i - 2,))
        self.assertEqual(bank.reject("i >= 0"), 0)
        # Does not admit predecessor, hence no violation on this edge.
        self.assertIsNone(bank.reject("i >= 2"))
        self.assertIsNone(bank.reject("i >= -1"))

    def test_rank(self):
        for name, rank in [("decrease", self.i * 0), ("lower_bound", -self.i)]:
            bank = self.bank(name, rank=rank)
            self.assertEqual(bank.reject("i >= 0"), 0)
            self.assertIsNone(bank.reject("i <= 0"))

    def test_scope(self):
        bank = Filter(self.loop)
        broken = replace(self.loop, invariant=self.i > 0)
        for values in ({}, {"old_n": 1}, {"old_n": False}, {"old_n": 0, "i": 0}):
            with self.assertRaises(ValueError):
                bank.add(broken, "init", values)
        for changed in [replace(broken, rank=-self.i), replace(broken, step=(self.i-2,))]:
            with self.assertRaises(ValueError):
                bank.add(changed, "init", {"old_n": 0})

    def test_batch_ablation(self):
        self.assertEqual([r["status"] for r in results()], ["UNKNOWN"]*3 + ["PROVED"])

    def test_offline(self):
        totals = [0, 0, 0]
        successes = []
        records = read(ROOT / "screen_witnesses.jsonl")
        self.assertEqual(len(records), 18)
        for job, saved in zip(programs(), records, strict=True):
            row = review(*job, saved)
            if "screen" not in row:
                continue
            for j, arm in enumerate(("direct", "screen")):
                sent = row[arm]["sent"]
                self.assertLessEqual(len(sent), BUDGET)
                totals[j] += len(sent)
                if row[arm]["proved"]:
                    successes.append((arm, row["case"]))
                    self.assertEqual(sent[-1]["domain"], "sat")
                    self.assertEqual(set(sent[-1]["checks"].values()), {"unsat"})
                    self.assertEqual(len(sent[-1]["checks"]), 5)
            totals[2] += row["audited"]
        self.assertEqual(totals, [80, 11, 241])
        self.assertEqual(successes, [("screen", "exchange/primary"), ("screen", "reserve/primary")])

    def test_observations(self):
        t = list(cases())[-1]
        result = explain(analyze(t.source, t.spec, 0))
        self.assertIn("除以 2 的余数", result)
        self.assertIn("大于 0 时取 1", result)
