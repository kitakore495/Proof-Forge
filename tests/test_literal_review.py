import unittest

from experiments.literal_review import neighbors, review
from experiments.adaptive_review import failures


class NeighborTests(unittest.TestCase):
    def test_one_change(self):
        self.assertEqual(set(neighbors("x >= 0 and y <= x + 2")), {
            "x >= -1 and y <= x + 2", "x >= 1 and y <= x + 2",
            "x >= 0 and y <= x + 1", "x >= 0 and y <= x + 3"})
        self.assertEqual(list(neighbors("True")), [])

    def test_proof_required(self):
        result = review(*next(failures()))
        self.assertIsNotNone(result["first"])
        self.assertGreater(result["counts"]["UNKNOWN"], 0)
