from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from experiments import external_review, mbpp_review
from proof_forge import first_match


class ExternalReviewTests(unittest.TestCase):
    def test_unpinned_inputs(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "data"
            path.write_bytes(b"[]")
            for module in (external_review, mbpp_review):
                with self.assertRaises(ValueError):
                    list(module.rows(path))

    def test_module_gap(self):
        for src in ("def f(x): return x\nf(0)", "x = 0", "def f(x): pass\ndef g(x): pass"):
            self.assertEqual(mbpp_review.screen(src)[0], "MODULE_GAP")
        self.assertEqual(mbpp_review.screen("def f(x")[0], "SYNTAX")

    def test_normalization(self):
        src = 'def f(a: int) -> int:\n    """double"""\n    return a + a'
        status, clean, labels = mbpp_review.screen(src)
        self.assertEqual(status, "UNMAPPED")
        self.assertEqual(labels, ["integer"])
        self.assertEqual(clean, "def f(a):\n    return a + a")

    def test_predicate_change(self):
        src = "def f(xs):\n    n=0\n    for x in xs:\n        if x>=0:\n            n+=1\n    return n"
        with patch.object(first_match, "_native", side_effect=AssertionError):
            self.assertEqual(mbpp_review.count(src, "value > 0"), "UNKNOWN")
            self.assertEqual(mbpp_review.count(src, "value >= 0"), "PROVED")

    def test_wrong_median(self):
        self.assertEqual(mbpp_review.assess(397, "def f(a,b,c): return a")["status"], "UNKNOWN")
