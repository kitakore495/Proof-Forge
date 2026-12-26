import json
from pathlib import Path
import unittest
from unittest.mock import patch

import z3

from experiments.range_cases import CASES
from proof_forge.check_cli import explain
from proof_forge.ranges import finite_sets
from proof_forge.sequence import analyze_scan


EX = Path(__file__).resolve().parents[1] / "examples"
SPEC = '[sequence]\ngoal="sum"'


class RangeTests(unittest.TestCase):
    def test_fixed_cases(self):
        for case, kind, correct, source in CASES:
            with self.subTest(case=case):
                spec = f'[sequence]\ngoal="{kind}"'
                data = analyze_scan(source, spec, 8)
                if not correct:
                    self.assertEqual("DISPROVED", data["status"])
                    self.assertNotEqual(data["evidence"]["actual"], data["evidence"]["expected"])
                elif case == "r10":
                    self.assertEqual("UNKNOWN", data["status"])
                else:
                    self.assertEqual("PROVED", data["status"])
                    self.assertEqual("PROVED", analyze_scan(source, data["proof"], 0)["status"])

    @patch("proof_forge.provider.request")
    def test_no_paid_request_for_old_ai_case(self, request):
        src = (EX / "encoded_sum.py").read_text()
        result = analyze_scan(src, SPEC, 0, deepseek=True)
        self.assertEqual("ranges", result["method"])
        self.assertIn("归纳范围", explain(result))
        self.assertIn("t <= 2", result["relations"])
        request.assert_not_called()

    def test_more_than_a_range(self):
        src = (EX / "discrete_sum.py").read_text()
        cached = (EX / "discrete_sum_ai.json").read_text()
        self.assertEqual("UNKNOWN", analyze_scan(src, SPEC, 5)["status"])
        ai = analyze_scan(src, SPEC, 5, candidates=cached)
        self.assertEqual("offline", ai["method"])
        result = analyze_scan(src, SPEC, 5, mode="finite")
        self.assertEqual("finite", result["method"])
        self.assertEqual("supplied", analyze_scan(src, result["proof"], 0)["method"])
        for proof in (ai["proof"], result["proof"]):
            self.assertEqual("DISPROVED", analyze_scan(src.replace("* 10", "* 9"), proof, 5)["status"])

    def test_missing_value_cannot_prove(self):
        source = (EX / "discrete_sum.py").read_text()
        bad = json.dumps({"relations": ["s == R0", "t == 0"]})
        data = analyze_scan(source, SPEC, 4, candidates=bad)
        self.assertEqual("UNKNOWN", data["status"])
        self.assertEqual("sat", data["steps"][-1]["checks"]["preserve"])

    def test_enum_cap(self):
        x = z3.Int("x")
        self.assertEqual([], finite_sets({"a": x % 5}, {"a": x % 2}, z3.BoolVal(True), cap=4))
        self.assertEqual(["a == 0 or a == 1"], finite_sets(
            {"a": z3.IntVal(0)}, {"a": x % 2}, z3.BoolVal(True), cap=2))

    @patch("proof_forge.sequence.ranges.infer", return_value=([], {"skipped": "budget"}))
    def test_incomplete_search(self, infer):
        src = (EX / "encoded_sum.py").read_text()
        data = analyze_scan(src, SPEC, 0)
        self.assertEqual("UNKNOWN", data["status"])
        self.assertIn("范围分析未完成", explain(data))
        self.assertEqual("DISPROVED", analyze_scan(src.replace("% 3", "% 4"), SPEC, 3)["status"])

    def test_depth_is_not_input_size(self):
        _, kind, _, source = CASES[3]
        info = analyze_scan(source, f'[sequence]\ngoal="{kind}"', 1)
        self.assertEqual("DISPROVED", info["status"])
        self.assertGreaterEqual(info["evidence"]["inputs"][0][0], 1000000)
        counter = CASES[10][-1]
        self.assertEqual("UNKNOWN", analyze_scan(counter, SPEC, 6)["status"])
        self.assertEqual("DISPROVED", analyze_scan(counter, SPEC, 7)["status"])
