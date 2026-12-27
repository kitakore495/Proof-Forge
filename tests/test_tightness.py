import unittest

from experiments.v4_followup import tightness


class TightnessTests(unittest.TestCase):
    def test_preserve_direction(self):
        guesses = list(tightness([("model", "z <= a and z >= 0 and z <= b and q <= c")]))
        self.assertEqual(guesses, [("tightness", "z == (a) or z == (b)")])

    def test_no_strict_or_nested(self):
        text = "(z <= a or z <= b) and z < c and z <= d and z <= d"
        self.assertFalse(list(tightness([("model", text)])))
