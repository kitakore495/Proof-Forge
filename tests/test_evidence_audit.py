import json
from pathlib import Path
import unittest
from unittest.mock import patch

from proof_forge.check_cli import bounded, explain
from proof_forge.recheck import sequence_spec
from proof_forge.sequence import analyze_scan


EX = Path(__file__).resolve().parents[1] / "examples"


def job(name):
    return dict(source=(EX / (name+".py")).read_text(),
                spec=(EX / (name+".toml")).read_text(), bound=0,
                candidates=None, deepseek=False, budget_ms=10000)


class EvidenceTests(unittest.TestCase):
    def test_no_replacement(self):
        data = job("split_choice")
        r = bounded(data)
        self.assertEqual(r["status"], "PROVED")
        r["proof"] = data["spec"] + '\nrelations=["R0 != R0"]'
        self.assertEqual(bounded(dict(data, recheck=json.dumps(r)))["status"], "INPUT_ERROR")
        r["relations"] = ["R0 != R0"]
        result = bounded(dict(data, recheck=json.dumps(r)))
        self.assertEqual(result["status"], "UNKNOWN")
        self.assertNotIn("rechecked", result)
        self.assertEqual([s["method"] for s in result["steps"]], ["supplied"])
        # Normal checks still allow a fresh proof after a bad hint.
        self.assertEqual(analyze_scan(data["source"], r["proof"], 0)["status"], "PROVED")

    def test_timeout_stops_replay(self):
        src = "def f(xs):\n    s=0\n    for x in xs:\n        s+=x\n    return s"
        spec = analyze_scan(src, '[sequence]\ngoal="sum"', 0)["proof"]
        with patch("proof_forge.sequence.query") as query:
            query.return_value.status = "timeout"
            result = analyze_scan(src, spec, 0, mode="recheck")
            self.assertEqual(query.call_count, 1)
            self.assertEqual(result["status"], "UNKNOWN")
            self.assertNotIn("反例搜索", explain(result))

    def test_old_direct_proof(self):
        spec = '[sequence]\ngoal="sum"'
        src = "def f(xs):\n    s=0\n    for x in xs:\n        s+=x\n    return s"
        data = analyze_scan(src, spec, 0)
        self.assertEqual(data["method"], "direct")
        self.assertIn("relations", data["proof"])
        data["proof"] = spec
        with patch("proof_forge.relations.infer", side_effect=AssertionError):
            text = sequence_spec(spec, data)
            self.assertEqual(analyze_scan(src, text, 0, mode="recheck")["method"], "supplied")
        del data["relations"]
        with self.assertRaises(KeyError):
            sequence_spec(spec, data)

    def test_typed_target(self):
        spec = '[count_match]\nmin_length=1\nwhen="value == 0"'
        for changed in ('true', '1.0'):
            with self.assertRaises(ValueError):
                sequence_spec(spec, {"proof": spec.replace("=1", "="+changed)})
        self.assertEqual(sequence_spec(spec, {"proof": spec+"\n# same"}), spec)

    def test_changed_pairs_target(self):
        data = job("subarray_sum")
        r = bounded(data)
        ok = bounded(dict(data, recheck=json.dumps(r)))
        self.assertEqual(ok["replay_kind"], "target")
        r["proof"] = r["proof"].replace("difference", "sum")
        self.assertEqual(bounded(dict(data, recheck=json.dumps(r)))["status"], "INPUT_ERROR")
