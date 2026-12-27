import operator
import unittest
from unittest.mock import patch

from experiments.position_design import compare, obligations
from experiments.reliability_review import generated
from proof_forge.interpreter import OPS
from proof_forge.symbolic import SYMBOLIC


class AuditTests(unittest.TestCase):
    def test_trace_sensitivity(self):
        self.assertEqual(generated(count=2)["steps"], 112)
        for table, op, mutant in [(OPS, "+", operator.sub), (SYMBOLIC, "%", operator.truediv)]:
            with self.subTest(op=op), patch.dict(table, {op: mutant}):
                with self.assertRaises(AssertionError):
                    generated(count=2)

    def test_local_position_laws(self):
        failures = {"any/near", "any/long", "first/near", "last/long",
                    "first/overwrite", "last/keep"}
        results = obligations()
        self.assertEqual(len(results), 18)
        for name, status in results.items():
            self.assertEqual(status, "sat" if name in failures else "unsat", name)

    def test_wrong_policies_are_observable(self):
        result = compare()
        self.assertEqual(len(result["counts"]), 8)
        self.assertEqual(set(result["first_mismatch"]), {"near/keep", "longest/overwrite"})
