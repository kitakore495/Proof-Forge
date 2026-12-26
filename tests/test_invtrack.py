import json
import tempfile
import unittest
from pathlib import Path

import z3

from experiments.public_inv import ROOT, evaluate, inventory, jobs, report
from proof_forge.invtrack import proposal, read_system, search, verify


def system(name):
    return read_system((ROOT / (name + ".sl")).read_text(encoding="utf8"))


class InvTrackTests(unittest.TestCase):
    def test_scope(self):
        self.assertEqual(len(list(inventory())), 67)
        selected = {name for name, _, _ in jobs()}
        self.assertEqual(len(selected), 23)
        self.assertFalse(selected.intersection({"inc", "dec", "w1", "anfp-new"}))

    def test_dec_and_vacuous(self):
        sys = system("dec")
        x, = sys.current
        self.assertEqual(verify(sys, x >= 0)["status"], "SAFE")
        self.assertEqual(verify(sys, x < 0)["checks"]["init"], "sat")
        self.assertEqual(verify(sys, x == 100)["checks"]["preserve"], "sat")
        self.assertEqual(verify(sys, z3.BoolVal(True))["checks"]["safety"], "sat")
        with self.assertRaises(ValueError):
            verify(sys, sys.nxt[0] >= 0)

    def test_next_state_not_implicitly_framed(self):
        sys = system("treax1")
        x, y = sys.current
        xp, yp = sys.nxt
        solver = z3.Solver()
        solver.add(sys.pre, sys.trans, x == 1, y == 5, xp == 2, yp == -50)
        self.assertEqual(solver.check(), z3.sat)
        self.assertEqual(verify(sys, x >= 1)["status"], "SAFE")

    def test_safe_without_termination(self):
        sys = system("ex11")
        c, = sys.current
        self.assertEqual(verify(sys, z3.And(c >= 0, c <= 4))["status"], "SAFE")
        solver = z3.Solver()
        solver.add(sys.trans, c == 4, sys.nxt[0] == 1)
        self.assertEqual(solver.check(), z3.sat)

    def test_untrusted_proposal(self):
        sys = system("inc")
        for expr in ("x! >= 0", "old_x == 0", "f(x)", "x * x >= 1"):
            with self.assertRaises(ValueError):
                proposal(sys, json.dumps({"invariant": expr}))

    def test_unsupported_layout(self):
        text = (ROOT / "dec.sl").read_text()
        for bad in (text.replace("x!", "xp"), text + "(exit)",
                    text.replace("(= x 100)", "(= x 100)) (reset")):
            with self.assertRaises(ValueError):
                read_system(bad)

    def test_joint_filters_bad_conjunct(self):
        sys = system("inc")
        inv = proposal(sys, '{"invariant":"x <= 100 and x == 0"}')
        self.assertEqual(verify(sys, inv)["status"], "UNKNOWN")
        self.assertEqual(search(sys, inv)["status"], "SAFE")

    def test_missing_or_duplicate(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "samples"
            for text in ("", '{"case":"x"}\n' * 2):
                path.write_text(text)
                with self.assertRaises(ValueError):
                    evaluate(path)

    def test_replay_public_sample(self):
        rows = evaluate(ROOT.parent / "inv_samples.jsonl")
        summary = report(rows)
        self.assertEqual(summary["total"], 23)
        self.assertEqual(summary["model_only"], ["ex23"])
        self.assertEqual(summary["counts"]["combined"]["SAFE"], 19)
        self.assertFalse(summary["joint_gain"] or summary["joint_loss"])
        for row in rows:
            if row["fallback"]:
                self.assertEqual(row["combined"], row["symbolic"])
            for arm in ("symbolic", "model", "combined"):
                if row[arm]["status"] == "SAFE":
                    self.assertEqual(row[arm]["checks"], dict(domain="sat", init="unsat",
                                                               preserve="unsat", safety="unsat"))
