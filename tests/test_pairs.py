from itertools import product
import json
import unittest
from unittest.mock import patch

from experiments.pair_review import controls, programs, previous, SOURCE, SPEC
from proof_forge.check_cli import bounded, explain
from proof_forge.pairs import analyze, expected


class PairsTests(unittest.TestCase):
    def test_fixed(self):
        before, after = list(previous()), list(programs())
        self.assertEqual(len(before), 21)
        self.assertEqual([t.source for t in before], [t.source for t in after])
        self.assertEqual([b.number for a, b in zip(before, after) if a != b], ["560"])
        r = analyze(SOURCE, SPEC, 0)
        self.assertEqual(r["status"], "PROVED")
        self.assertIn("频次", explain(r))
        self.assertEqual(r["mapping"], ("answer", "total"))

    def test_pair_oracle(self):
        for n in range(5):
            for xs in product((-1, 0, 1), repeat=n):
                for k in range(-2, 3):
                    direct = sum(sum(xs[i:j]) == k for j in range(1, n+1) for i in range(j))
                    self.assertEqual(expected(xs, "prefix_sum", "difference", k), direct)

    def test_transfer(self):
        for task in controls():
            with self.subTest(case=task.key):
                r = analyze(task.source, task.spec, 5)
                self.assertEqual(r["status"], "DISPROVED" if task.variant == "bug" else "PROVED")

    def test_mutations(self):
        lines = SOURCE.splitlines()
        lines[-3], lines[-2] = lines[-2], lines[-3]
        for source in ("\n".join(lines), SOURCE.replace("{0: 1}", "{}"),
                       SOURCE.replace("total - k", "k - total"),
                       SOURCE.replace("total += x", "total -= x"),
                       SOURCE.replace("return answer", "return answer + 1"),
                       SOURCE.replace("seen[total]", "seen[total + 1]")):
            with self.subTest(source=source):
                result = analyze(source, SPEC, 5)
                self.assertEqual(result["status"], "DISPROVED")
                evidence = result["evidence"]
                xs, k = evidence["inputs"]
                self.assertNotEqual(evidence["actual"], evidence["expected"])
                self.assertEqual(evidence["expected"], sum(sum(xs[i:j]) == k
                    for j in range(1, len(xs)+1) for i in range(j)))

    def test_reject(self):
        for old, new in [("seen.get(total - k, 0)", "seen[total - k]"),
                         ("total - k, 0", "total - k, False"), ("total += x", "k += x"),
                         ("total += x", "seen = x"), ("total += x", "total += _read"),
                         ("seen.get(total, 0)", "seen.pop(total, 0)"),
                         ("total += x", "total += sum(nums)"),
                         ("seen[total]", "nums[total]"), ("{0: 1}", "{**nums}"),
                         ("total += x", "total += _read + seen.get(x, 0)")]:
            with self.subTest(change=new), self.assertRaises(ValueError):
                analyze(SOURCE.replace(old, new), SPEC, 0)
        with self.assertRaises(ValueError):
            analyze(SOURCE, SPEC+'extra = 0', 0)

    def test_unknown_and_replay_failure(self):
        bad = SOURCE.replace("{0: 1}", "{}")
        self.assertEqual(analyze(bad, SPEC, 0)["status"], "UNKNOWN")
        with patch("proof_forge.pairs._native", return_value=-100):
            self.assertEqual(analyze(bad, SPEC, 3)["status"], "CHECK_ERROR")
        with patch("proof_forge.pairs.solve", return_value=("unknown", None)):
            self.assertEqual(analyze(SOURCE, SPEC, 1)["status"], "UNKNOWN")

    def test_cli(self):
        job = dict(source=SOURCE, spec=SPEC, bound=0, deepseek=False, candidates=None, budget_ms=8000)
        result = bounded(job)
        self.assertEqual(result["status"], "PROVED")
        self.assertEqual(bounded(dict(job, recheck=json.dumps(result)))["rechecked"], "list")
        self.assertEqual(bounded(dict(job, deepseek=True))["status"], "INPUT_ERROR")
