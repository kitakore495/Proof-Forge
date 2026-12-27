from copy import deepcopy
from dataclasses import replace
from itertools import combinations
import unittest

import z3

from experiments.v4_cases import examples
from proof_forge.composition import compose, conjunction, replay_minimum, Space
from proof_forge.core import verify
from proof_forge.frontend import parse
from proof_forge.synthesis import attempt
from proof_forge.vocabulary import clauses, vocabulary


SOURCE = """def lag(n):
    a = 0
    b = 0
    while n > 0:
        b = a
        a += 1
        n -= 1
    return b
"""
SPEC = '[contract]\nrequires = "old_n >= 1"\nensures = "result == old_n - 1"'


class CompositionTests(unittest.TestCase):
    def setUp(self):
        self.fn = parse(SOURCE)
        self.seed = attempt(self.fn, SPEC, "n >= 0", "n", 1000)
        self.pool = vocabulary(self.fn, self.seed, [
            ("a", "n + a == old_n and b > 0"),
            ("b", "b == a - 1 or a == 0"),
            ("c", "n > 0 or b == -4"),
        ], symbolic=False)

    def run_pool(self, pool):
        return compose(self.fn, SPEC, self.seed, pool, lambda: 1000)

    def test_mutual_selection(self):
        # Two incorrect complete answers still contain a sufficient subset.
        solved, trace = self.run_pool(self.pool)
        self.assertEqual(solved.report.verdict, "PROVED")
        self.assertEqual(trace["chosen"], [0, 2])
        self.assertEqual(replay_minimum(self.fn, SPEC, trace, 1000).text, solved.text)
        for size in (0, 1):
            for subset in combinations(range(len(self.pool)), size):
                text = conjunction(self.seed.invariant, self.pool, subset)
                self.assertNotEqual(attempt(self.fn, SPEC, text, "n", 1000).report.verdict, "PROVED")

    def test_completeness_against_enumeration(self):
        # Every sub-vocabulary of this tiny example is checked by brute force.
        for size in range(5):
            for indices in combinations(range(4), size):
                pool = [self.pool[i] for i in indices]
                proof, trace = self.run_pool(pool)
                expected = next((k for k in range(size+1)
                                 for sub in combinations(range(size), k)
                                 if attempt(self.fn, SPEC, conjunction("n >= 0", pool, sub),
                                            "n", 1000).report.verdict == "PROVED"), None)
                if expected is None:
                    self.assertIsNone(proof)
                    self.assertEqual(trace["outcome"], "exhausted")
                else:
                    self.assertEqual(len(trace["chosen"]), expected)

    def test_bad_lower_bound(self):
        _, trace = self.run_pool(self.pool)
        for key, val in [("samples", []), ("chosen", [0, 0]), ("chosen", [0, 1, 2]),
                         ("chosen", [-1]), ("chosen", [True]), ("rank", "0")]:
            with self.assertRaises(ValueError):
                replay_minimum(self.fn, SPEC, {**trace, key: val}, 1000)
        forged = deepcopy(trace)
        forged["samples"][0]["values"]["old_n"] = 0
        with self.assertRaises(ValueError):
            replay_minimum(self.fn, SPEC, forged, 1000)

    def test_invalid_seed_or_predicate(self):
        wrong = attempt(self.fn, SPEC, "n > 0", "n", 1000)
        with self.assertRaises(ValueError):
            compose(self.fn, SPEC, wrong, [], lambda: 1000)
        with self.assertRaises(ValueError):
            Space(self.seed.model, [{"text": "eval(x)"}])
        with self.assertRaises(ValueError):
            verify(replace(self.seed.model, invariant=z3.FreshBool()), 1000)

    def test_nonmonotone_preservation(self):
        # n > 0 fails preservation on n=1; an unrelated predicate cannot
        # repair an edge it also admits. A predecessor exclusion can.
        loop = self.seed.model
        space = Space(loop, [{"text": "n > 0"}, {"text": "a > 2"}])
        space.learn(dict(obligation="preserve", choice=[0],
                         values={"old_n": 1, "n": 1, "a": 0, "b": 0}))
        x, y = space.switches
        self.assertEqual(space.solver.check(x, z3.Not(y)), z3.unsat)
        self.assertEqual(space.solver.check(x, y), z3.sat)
        self.assertEqual(space.solver.check(z3.Not(x), z3.Not(y)), z3.sat)

    def test_comments_and_or(self):
        self.assertEqual(list(clauses("a == 1 and (b == 2 or n == 0) # ignore")),
                         ["a == 1", "b == 2 or n == 0"])
        self.assertIn("and", conjunction("n >= 0 # ignore", self.pool, [0]))

    def test_aligned_quotient(self):
        t = next(examples())
        fn = parse(t.source)
        seed = attempt(fn, t.spec, "low >= old_low and high == old_high and count >= 0",
                       "high - low", 1000)
        pool = vocabulary(fn, seed)
        proof, trace = compose(fn, t.spec, seed, pool, lambda: 1000)
        self.assertEqual(len(trace["chosen"]), 3)
        self.assertEqual(proof.report.verdict, "PROVED")
