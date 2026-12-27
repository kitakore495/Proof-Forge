import copy
import json
from pathlib import Path
import unittest

from experiments.transfer_cases import cases
from experiments.transfer_review import evaluate, find
from proof_forge.frontend import parse
from proof_forge.synthesis import attempt
from experiments.patch_review import trial


def read(name):
    path = Path(__file__).parents[1] / "experiments" / name
    return list(map(json.loads, path.read_text(encoding="utf8").splitlines()))


class EvidenceTests(unittest.TestCase):
    def test_replay(self):
        rows = read("transfer_samples.jsonl")
        repeats = read("repeat_samples.jsonl")
        self.assertEqual(12, len(rows))
        self.assertEqual(9, sum(r["eligible"] for r in rows))
        for i, (t, a, b) in enumerate(zip(cases(), rows, repeats, strict=True)):
            with self.subTest(case=t.key):
                self.assertEqual(a["seed"], b["seed"])
                result = evaluate(t, a, i)
                repeat = trial(t, i, archive=b)
                if not a["eligible"]:
                    self.assertNotIn("answers", a)
                    continue
                self.assertEqual(set(result["scores"]), {"single", "control", "pair"})
                self.assertEqual(set(repeat["arms"]), {"replace", "append", "symbolic"})
                for score in result["scores"].values():
                    for arm in ("alone", "merged"):
                        if score[arm]["status"] == "PROVED":
                            self.assertEqual(5, len(score[arm]["checks"]))
                            self.assertEqual({"unsat"}, set(score[arm]["checks"].values()))
                    if score["alone"]["status"] == "PROVED":
                        self.assertEqual("PROVED", score["merged"]["status"])

    def test_collision(self):
        t = next(cases())
        row = read("transfer_samples.jsonl")[0]
        seed = row["seed"]
        model = attempt(parse(t.source), t.spec, seed["invariant"], seed["rank"], 1000).model
        good, bad = find(t, model)
        self.assertEqual(good["inputs"], bad["inputs"])
        self.assertNotEqual(good["exit"], bad["exit"])
        self.assertNotEqual(good["inputs"], find(t, model, good["inputs"])["inputs"])

    def test_forged_states(self):
        original = read("transfer_samples.jsonl")[0]
        for field in ("bad", "pair", "control"):
            row = copy.deepcopy(original)
            row["evidence"][field] = row["evidence"]["bad" if field == "pair" else "pair"]
            with self.assertRaises(ValueError):
                evaluate(next(cases()), row, 0)
        row = copy.deepcopy(original)
        row["answers"]["pair"]["prompt_hash"] = "stale"
        with self.assertRaises(ValueError):
            evaluate(next(cases()), row, 0)
