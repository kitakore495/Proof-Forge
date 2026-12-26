import tempfile
import unittest
from pathlib import Path

from experiments.holdout import ARMS, TASKS, evaluate, score
from experiments.transport import save_transfer, summary
from experiments.paired import contracts
from proof_forge.synthesis import contract_only


class PilotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "experiments" / "pilot.jsonl"
        cls.rows = {r["case"]: r for r in evaluate(path)}

    def test_all_pairs(self):
        self.assertEqual(set(self.rows), set(TASKS))
        self.assertEqual([r["category"] for r in self.rows.values()],
                         ["NEITHER", "UNRESOLVED", "BOTH", "SYMBOLIC_ONLY", "NEITHER", "NEITHER"])

    def test_strict_score(self):
        states = dict.fromkeys(ARMS, "HINT_GAP")
        states["model"] = "BOTH_TRANSFER"
        self.assertEqual(score(states), "MODEL_ONLY")
        states["base"] = "CHECK_INCONCLUSIVE"
        self.assertEqual(score(states), "UNRESOLVED")
        states["base"] = "CONFLICT"
        with self.assertRaises(ValueError):
            score(states)

    def test_orientation_and_export(self):
        for name, origin, target in (("toggle", "A", 1), ("bundle", "B", 0)):
            row = self.rows[name]
            self.assertEqual(summary(row)["model_origins"], origin)
            with tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp) / "transfer.toml"
                save_transfer(row, out)
                self.assertEqual(contract_only(out.read_text()), contracts(TASKS[name])[target])
                with self.assertRaises(FileExistsError):
                    save_transfer(row, out)

    def test_reject_inadequate_hint(self):
        with self.assertRaises(ValueError):
            save_transfer(self.rows["split"], None)

    def test_missing_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "empty"
            path.touch()
            self.assertTrue(all(r["category"] == "UNRESOLVED" for r in evaluate(path)))
