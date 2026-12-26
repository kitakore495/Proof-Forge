import json
import tempfile
import unittest
from pathlib import Path

from experiments.exit_study import assess, checked_witness, replay
from proof_forge.frontend import parse
from proof_forge.strengthen import eligible, extend, initial, template_repair
from proof_forge.symbolic import read_spec


FN = parse("""def clock(t):
    while t >= 24:
        t -= 24
    return t
""")
SPEC = """[contract]
requires = "old_t >= 0"
ensures = "result == old_t % 24"
[proof]
invariant = "t >= 0"
rank = "t"
"""


class StrengthenTests(unittest.TestCase):
    def test_preserve_rank(self):
        seed = initial(FN, SPEC)
        self.assertTrue(eligible(seed.report))
        trial = extend(FN, SPEC, "(old_t - t) % 24 == 0")
        self.assertEqual(trial.report.verdict, "PROVED")
        self.assertEqual(trial.rank, seed.rank)
        self.assertEqual(read_spec(trial.text, True)["contract"], read_spec(SPEC, True)["contract"])

    def test_vacuous_strengthening(self):
        trial = extend(FN, SPEC, "t != t")
        self.assertEqual(trial.report.checks["exit"].status, "unsat")
        self.assertEqual(trial.report.checks["init"].status, "sat")
        self.assertEqual(trial.report.verdict, "UNKNOWN")

    def test_bad_rank_excluded(self):
        with self.assertRaises(ValueError):
            extend(FN, SPEC.replace('rank = "t"', 'rank = "0"'), "t >= 0")

    def test_invalid_clause(self):
        for raw in ('{"clause":"t >= 0","rank":"0"}', '{"clause":"exec(x)"}',
                    '{"clause":"t >= 0) or (t < 0"}', '{"clause":42}'):
            result, _ = assess(FN, SPEC, dict(content=raw), "witness")
            self.assertEqual(result["status"], "INVALID")

    def test_witness_validation(self):
        seed = initial(FN, SPEC)
        self.assertTrue(checked_witness(seed, {"t": 1, "old_t": 0}))
        for values in ({"t": 0, "old_t": 0}, {"old_t": 0}, {"t": True, "old_t": 0}):
            with self.assertRaises(ValueError):
                checked_witness(seed, values)

    def test_template(self):
        fn = parse("def drain(t):\n    while t > 0:\n        t -= 1\n    return t\n")
        spec = SPEC.replace("old_t % 24", "0").replace('invariant = "t >= 0"', 'invariant = "0 == 0"')
        self.assertEqual(template_repair(fn, spec)["status"], "PASS")

    def test_duplicate_and_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "data"
            for raw in ("", (json.dumps(dict(case="x", arm="add")) + "\n") * 2):
                path.write_text(raw)
                with self.assertRaises(ValueError):
                    replay(path)

    def test_stride_positive_and_negative(self):
        from proof_forge.stride import repair
        self.assertEqual(repair(FN, SPEC)[1].report.verdict, "PROVED")
        fn = parse("def f(t):\n    while t < 0:\n        t += 24\n    return t\n")
        spec = SPEC.replace("old_t >= 0", "old_t <= 0").replace('invariant = "t >= 0"', 'invariant = "t < 24"').replace('rank = "t"', 'rank = "-t"')
        self.assertEqual(repair(fn, spec)[1].report.verdict, "PROVED")

    def test_no_repair_false_contract(self):
        from proof_forge.stride import repair
        self.assertEqual(repair(FN, SPEC.replace("result == old_t % 24", "result == 0")), (None, None))

    def test_nonconstant_step(self):
        from proof_forge.stride import repair
        fn = parse("def f(t):\n    while t > 0:\n        t = t // 2\n    return t\n")
        spec = SPEC.replace("result == old_t % 24", "result == 0").replace('invariant = "t >= 0"', 'invariant = "0 == 0"')
        self.assertEqual(repair(fn, spec), (None, None))

    def test_frozen_and_exploratory(self):
        from experiments.exit_report import report
        data = report(Path(__file__).resolve().parents[1] / "experiments" / "exit_samples.jsonl")
        self.assertEqual(set(data["eligible"]), {"clock", "halve", "stairs"})
        self.assertEqual(data["frozen"]["template"]["passed"], ["stairs"])
        self.assertEqual(data["frozen"]["witness"]["passed"], [])
        self.assertTrue(all(data["exploratory_stride"].values()))
