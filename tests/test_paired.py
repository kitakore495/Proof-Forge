import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from experiments import paired as p
from experiments.cross_contracts import cases
from proof_forge.frontend import parse
from proof_forge.crosscheck import compare


class PairedTests(unittest.TestCase):
    def test_balance_development(self):
        for name, source, a, b in cases():
            if name in ("transfer", "stride"):
                self.assertEqual(compare(parse(source), a, b, mode="balance")["status"],
                                 "BOTH_TRANSFER")

    def test_positive_controls_and_budget(self):
        rows = list(p.rows())
        self.assertEqual(len(rows), 16)
        for row in rows:
            if row["arm"] == "control":
                self.assertEqual(row["status"], "BOTH_TRANSFER")
            if row["arm"] == "balance":
                for hint in row["hints"].values():
                    self.assertLessEqual(int(hint["log"][0].split("：")[1].split()[0]), 64)

    def test_prompt_strips_proof(self):
        _, source, a, _ = next(cases())
        self.assertNotIn("[proof]", p.prompt(source, a))

    def test_no_key(self):
        with patch.dict("os.environ", {}, clear=True), patch.object(p, "request") as req:
            with self.assertRaises(ValueError):
                p.capture(None)
            req.assert_not_called()

    def test_wrong_fields(self):
        with self.assertRaises(ValueError):
            p.attach("", '{"rank":"x","invariant":"x >= 0","ensures":"True"}')

    def setUp(self):
        self.task = p.TASKS["remainder"]
        self.records = {("remainder", side): dict(
            digest=p.digest(p.prompt(self.task[0], spec)),
            content=json.dumps(dict(zip(("invariant", "rank"), p.CONTROLS["remainder"]))))
            for side, spec in zip("AB", p.contracts(self.task))}

    def replay(self):
        return p.replay("remainder", self.task, self.records)

    def test_recheck(self):
        self.assertEqual(self.replay()["status"], "BOTH_TRANSFER")
        self.records["remainder", "B"]["content"] = '{"rank":"0","invariant":"0 == 0"}'
        self.assertEqual(self.replay()["status"], "HINT_GAP")

    def test_stale(self):
        self.records["remainder", "A"]["digest"] = "changed"
        self.assertEqual(self.replay()["status"], "INCOMPLETE_PAIR")

    def test_reject_call(self):
        self.records["remainder", "A"]["content"] = '{"rank":"f()","invariant":"0 == 0"}'
        self.assertEqual(self.replay()["status"], "INVALID_PROPOSAL")

    def test_capture_failure_and_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {"DEEPSEEK_API_KEY": "test"}), \
                patch.object(p, "request", side_effect=TimeoutError) as req:
            path = Path(tmp) / "responses.jsonl"
            p.capture(path)
            self.assertEqual(req.call_count, 8)
            with self.assertRaises(FileExistsError):
                p.capture(path)
            lines = path.read_text().splitlines()
            self.assertEqual(json.loads(lines[0])["error"], "TimeoutError")
            path.write_text(lines[0] + "\n" + lines[0])
            with self.assertRaises(ValueError):
                list(p.rows(path))

    def test_capture_roundtrip_no_network(self):
        fake = dict(model="fixture", usage={"total_tokens": 7},
                    content='{"rank":"n","invariant":"n >= 0 and n % 5 == old_n % 5"}')
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {"DEEPSEEK_API_KEY": "test"}), \
                patch.object(p, "urlopen") as url:
            response = url.return_value.__enter__.return_value
            response.read.return_value = json.dumps(dict(
                model=fake["model"], usage=fake["usage"],
                choices=[{"message": {"content": fake["content"]}}])).encode()
            path = Path(tmp) / "responses.jsonl"
            p.capture(path)
            self.assertEqual(url.call_count, 8)
            with patch.dict(p.TASKS, {"remainder": self.task}, clear=True):
                result = list(p.rows(path))[-1]
            self.assertEqual(result["status"], "BOTH_TRANSFER")
            self.assertEqual(result["metadata"]["A"]["usage"]["total_tokens"], 7)
