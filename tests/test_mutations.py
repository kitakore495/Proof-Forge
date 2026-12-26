import tempfile
import unittest
from pathlib import Path

from experiments.mutation_cases import DOMAIN, variants, suites
from experiments.mutations import export, reference, sample, symbolic, validate


class MutationTests(unittest.TestCase):
    def test_fixture_truth_and_inputs(self):
        counts = dict(control=0, equivalent=0, bug=0)
        for family, edit, source, contract, oracle, anchors in variants():
            _, wrong = reference(family, source, contract, oracle)
            if edit == "control":
                self.assertFalse(wrong)
                counts["control"] += 1
            else:
                self.assertEqual(not wrong, edit == "same")
                counts["bug" if wrong else "equivalent"] += 1
            for key, inputs in suites(anchors).items():
                self.assertEqual(len(set(inputs)), 10 if key == "smoke" else 64)
                self.assertTrue(set(inputs).issubset(DOMAIN))
        self.assertEqual(counts, dict(control=5, equivalent=2, bug=14))

    def test_real_witness(self):
        name, _, src, contract, oracle, anchors = next(
            row for row in variants() if row[:2] == ("shipping", "edge"))
        fn, wrong = reference(name, src, contract, oracle)
        self.assertEqual(set(wrong), {799})
        self.assertEqual(sample(fn, oracle, suites(anchors)["smoke"])["status"], "NO_HIT")
        result = symbolic(src, contract)
        self.assertEqual(result["status"], "DISPROVED")
        validate({"bmc": result}, wrong)

    def test_finite_bound(self):
        _, _, src, contract, _, _ = next(row for row in variants()
                                         if row[:2] == ("billing", "late"))
        self.assertEqual(symbolic(src, contract)["status"], "NO_WITNESS")

    def test_fail_closed(self):
        with self.assertRaises(AssertionError):
            validate({"check": {"status": "PROVED"}}, {1: (0, 2)})
        with self.assertRaises(AssertionError):
            validate({"random64": dict(status="DISPROVED", input=0, actual=0, expected=1)}, {})

    def test_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "example"
            export("shipping_edge", folder)
            self.assertTrue((folder / "case.toml").exists())
            with self.assertRaises(FileExistsError):
                export("shipping_edge", folder)
            with self.assertRaises(ValueError):
                export("other", folder)
