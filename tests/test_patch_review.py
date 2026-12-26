import json
from pathlib import Path
import unittest

from experiments.patch_cases import cases
from experiments.patch_review import eligible, evaluate, trial


class PatchTests(unittest.TestCase):
    def test_replay(self):
        path = Path(__file__).parents[1] / "experiments" / "patch_samples.jsonl"
        rows = list(map(json.loads, path.read_text(encoding="utf8").splitlines()))
        for i, (t, row) in enumerate(zip(cases(), rows, strict=True)):
            result = trial(t, i, archive=row)
            self.assertTrue(eligible(dict(status=result["baseline"], selected=result["seed"])))
            for arm in result["arms"].values():
                if arm["status"] == "PROVED":
                    self.assertEqual(5, len(arm["checks"]))
                    self.assertEqual({"unsat"}, set(arm["checks"].values()))
        rows[0]["fingerprint"] = "wrong"
        with self.assertRaises(ValueError):
            trial(next(cases()), 0, archive=rows[0])

    def test_contradiction_cannot_win(self):
        t = next(cases())
        seed = dict(invariant="high == old_high", rank="high - low")
        arms = evaluate(t, seed, dict(replace={"condition": "1 == 0"},
                                      append={"condition": "low < low"}))
        for mode in ("append", "replace"):
            self.assertEqual("sat", arms[mode]["checks"]["init"])
            self.assertEqual("UNKNOWN", arms[mode]["status"])
