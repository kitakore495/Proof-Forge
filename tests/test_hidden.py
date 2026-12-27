import json
import unittest
from unittest.mock import patch

from experiments.hidden_review import ANSWERS, CASES, FROZEN, digest, jobs, read, verify
from proof_forge.check_cli import bounded, explain
from proof_forge.relations import features
from proof_forge.sequence import analyze_scan


class HiddenTests(unittest.TestCase):
    def setUp(self):
        case = next(c for c in CASES if c[0] == "packed")
        self.src, self.spec = case[2], f'[sequence]\ngoal="{case[1]}"'
        self.obj = {"features": ["(t - 10) // 3"]}

    def test_validation(self):
        for invalid in ([], ["x"], ["t* t"], ["R0"], ["t//0"], ["t.__class__"],
                        ["eval(t)"], ["1"], ["t==0"], ["t"]*13, [True]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                features(invalid, ["t"])
        self.assertEqual(features(["t", "t+1", "t + 1"], ["t"]), ["t + 1"])

    def test_no_hidden_assumption(self):
        r = analyze_scan(self.src, self.spec, 0, candidates=json.dumps(self.obj))
        self.assertEqual(r["method"], "features")
        self.assertIn("候选表达式", explain(r))
        self.assertEqual(analyze_scan(self.src, r["proof"], 0)["method"], "supplied")
        bad = self.src.replace("t=10", "t=13")
        self.assertEqual(analyze_scan(bad, r["proof"], 5)["status"], "DISPROVED")
        wrong = json.dumps({"features": ["(t - 9) // 3"]})
        self.assertEqual(analyze_scan(self.src, self.spec, 0, candidates=wrong)["status"], "UNKNOWN")

    @patch("proof_forge.provider.configured_key", return_value="fake")
    @patch("proof_forge.provider.request")
    def test_single_request(self, request, _):
        request.return_value = dict(content=json.dumps(self.obj))
        r = analyze_scan("# private\n"+self.src, self.spec, 0, deepseek="features")
        self.assertEqual(r["status"], "PROVED")
        self.assertEqual(r["api_calls"], 1)
        request.assert_called_once()
        prompt = request.call_args.args[0]
        self.assertNotIn("private", prompt)
        self.assertIn("features", prompt)
        request.return_value = dict(content='{"features":["open(t)"]}')
        r = analyze_scan(self.src, self.spec, 0, deepseek="features")
        self.assertEqual(r["status"], "UNKNOWN")
        self.assertIn("proposal_error", r)

    def test_wrong_mode(self):
        result = bounded(dict(source="def f(x): return x", spec="[contract]",
                              deepseek="features", candidates=None, bound=0, budget_ms=5000))
        self.assertEqual(result["status"], "INPUT_ERROR")

    def test_frozen(self):
        self.assertEqual(len(read(FROZEN)), 17)
        wins = []
        with patch("proof_forge.provider.request", side_effect=AssertionError):
            for job, record in zip(jobs(), read(ANSWERS), strict=True):
                key, arm, text, src, spec, _, _ = job
                self.assertEqual((key, arm, digest(text)),
                                 (record["name"], record["arm"], record["prompt_hash"]))
                row = verify(src, spec, record["answer"])
                if row["status"] == "PROVED":
                    wins.append((key, arm))
        self.assertEqual(wins, [(k, "features") for k in (
            "sum_tag", "parity", "shift_tail", "partition", "weighted", "packed")])
