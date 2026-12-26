from functools import partial
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from proof_forge.sequence import analyze_scan as scan
from proof_forge.check_cli import explain
from experiments.relations_set import CASES
from experiments.relations_extra import CASES as EXTRA


# Preserve v3.16 control and provider tests even when newer local proofs succeed.
analyze_scan = partial(scan, mode="full")
EX = Path(__file__).resolve().parents[1] / "examples"
SOURCE = (EX / "encoded_sum.py").read_text()
SPEC = (EX / "encoded_sum.toml").read_text()
GOOD = (EX / "encoded_sum_ai.json").read_text()


class RelationTests(unittest.TestCase):
    def test_offline_matrix(self):
        for case, kind, correct, src in CASES + EXTRA:
            with self.subTest(case=case):
                res = analyze_scan(src, f'[sequence]\ngoal="{kind}"', 8)
                if not correct:
                    self.assertEqual("DISPROVED", res["status"])
                elif case in ("x01", "x02", "x03", "x04"):
                    self.assertEqual("UNKNOWN", res["status"])
                else:
                    self.assertEqual("PROVED", res["status"])
                    self.assertEqual("PROVED", analyze_scan(src, res["proof"], 0)["status"])
                self.assertEqual(0, res["api_calls"])

    def test_alias_collision(self):
        src = SOURCE.replace("s, t", "R0, t").replace("s +", "R0 +")
        res = analyze_scan(src, SPEC, 2)
        self.assertIn("_R0", res["roles"])
        self.assertEqual("UNKNOWN", res["status"])

    def test_untrusted_proposals(self):
        for rule in ["s == R0", "s != s", "s == R0 and t == 0", "f(s) == R0", "x == R0"]:
            r = analyze_scan(SOURCE, SPEC, 3, candidates=json.dumps({"relations": [rule]}))
            self.assertEqual("UNKNOWN", r["status"])
            self.assertNotIn("proof", r)
            self.assertIn("UNKNOWN", explain(r))

    def test_cached_and_stale(self):
        res = analyze_scan(SOURCE, SPEC, 4, candidates=GOOD)
        self.assertEqual("offline", res["method"])
        self.assertEqual("supplied", analyze_scan(SOURCE, res["proof"], 4)["method"])
        changed = SOURCE.replace("% 3", "% 4")
        self.assertEqual("DISPROVED", analyze_scan(changed, res["proof"], 4)["status"])

    @patch("proof_forge.provider.configured_key", return_value="test")
    @patch("proof_forge.provider.request", return_value={"content": GOOD})
    def test_one_call_after_local_failure(self, request, key):
        for source in [SOURCE.replace("% 3", "% 4"), SOURCE.replace(" + t // 3", "")]:
            self.assertNotEqual("UNKNOWN", analyze_scan(source, SPEC, 4, deepseek=True)["status"])
        request.assert_not_called()
        res = analyze_scan(SOURCE, SPEC, 4, deepseek=True)
        self.assertEqual("deepseek", res["method"])
        self.assertEqual(1, res["api_calls"])
        request.assert_called_once()
        self.assertIn("DeepSeek", explain(res))

    @patch("proof_forge.provider.configured_key", return_value="test")
    @patch("proof_forge.provider.request", side_effect=TimeoutError("private"))
    def test_failure_stays_unknown(self, request, key):
        result = analyze_scan(SOURCE, SPEC, 4, deepseek=True)
        self.assertEqual("UNKNOWN", result["status"])
        self.assertNotIn("private", explain(result))
