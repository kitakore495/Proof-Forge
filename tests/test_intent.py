import io
import json
from contextlib import redirect_stdout
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from proof_forge.intent import decode, propose
from proof_forge.sequence import analyze_scan, expected
from proof_forge.wizard import main


EX = Path(__file__).resolve().parents[1] / "examples"
ROB = (EX / "rob.py").read_text()
PARALLEL = """def earn(xs):
    b, a = 0, 0
    for x in xs:
        a, b = b, max(a+x, b)
    return b"""
REPLY = '{"kind":"gap1","examples":[[[5,1,5],10]]}'


def scan(src, gap):
    return analyze_scan(src, f'[sequence]\ngoal="gap{gap}"', 6)


class IntentTests(unittest.TestCase):
    def test_parameters(self):
        self.assertEqual(decode('{"kind":"batch","k":4,"v":5,"examples":[]}'),
                         ("每4个得5分", []))
        self.assertEqual(decode(REPLY)[1], ["[5, 1, 5]=10"])

    def test_invalid_payload(self):
        for obj in [{"kind": "pages", "k": True}, {"kind": "mod", "k": 0},
                    {"kind": "gap1", "code": "pass"}, {"kind": "gap4"},
                    {"kind": "unsupported"}, {"kind": "ambiguous"},
                    {"kind": "sum", "examples": [[[], False]]}]:
            with self.assertRaises(ValueError):
                decode(json.dumps({"examples": [], **obj}))

    @patch("proof_forge.provider.configured_key", return_value="test")
    @patch("proof_forge.provider.request", side_effect=TimeoutError("private"))
    def test_network_failure(self, request, key):
        with self.assertRaisesRegex(ValueError, "无法连接") as result:
            propose("测试")
        self.assertNotIn("private", str(result.exception))

    @patch("proof_forge.provider.configured_key", return_value="test")
    @patch("proof_forge.provider.request", return_value={"content": REPLY})
    def test_confirmation_and_privacy(self, request, key):
        with TemporaryDirectory() as folder, redirect_stdout(io.StringIO()):
            src = Path(folder) / "local.py"
            src.write_text(ROB.replace("rob(", "private_function("))
            path = src.with_suffix(".toml")
            args = [str(src), "--problem", "不取相邻项"]
            self.assertEqual(2, main(args+["--confirm"]))
            request.assert_not_called()
            with patch("sys.stdin.isatty", return_value=False):
                self.assertEqual(0, main(args))
                self.assertFalse(path.exists())
            self.assertNotIn("private_function", request.call_args.args[0])
            with patch("sys.stdin.isatty", return_value=True), patch("builtins.input", return_value="y"):
                self.assertEqual(2, main(args+["--example", "[5,1,5]=5"]))
                self.assertFalse(path.exists())
                self.assertEqual(0, main(args))
                self.assertEqual(path.read_text(), (EX / "rob.toml").read_text())

    @patch("proof_forge.intent.propose", return_value=("至少跳过1项的最大总和", ["[5,1,5]=5"]))
    def test_model_example_conflict(self, propose_mock):
        with TemporaryDirectory() as folder, redirect_stdout(io.StringIO()):
            src = Path(folder) / "local.py"
            src.write_text(ROB)
            self.assertEqual(2, main([str(src), "--problem", "题面"]))
            self.assertFalse(src.with_suffix(".toml").exists())


class GapTests(unittest.TestCase):
    def test_independent_subsets(self):
        for n in range(6):
            for xs in product((-2, 0, 3), repeat=n):
                for k in range(4):
                    best = 0
                    for mask in range(1 << n):
                        indices = [i for i in range(n) if mask & (1 << i)]
                        if all(j-i > k for i, j in zip(indices, indices[1:])):
                            best = max(best, sum(xs[i] for i in indices))
                    self.assertEqual(best, expected(f"gap{k}", xs))

    def test_all_distances(self):
        for k in range(4):
            names = "abcd"[:k+1]
            setup = "".join(f"    {v} = 0\n" for v in names)
            shift = "".join(f"        {a} = {b}\n" for a, b in zip(names, names[1:]))
            src = ("def solve(xs):\n" + setup + "    for x in xs:\n"
                   + f"        t = max(a+x, {names[-1]})\n" + shift
                   + f"        {names[-1]} = t\n    return {names[-1]}")
            self.assertEqual("PROVED", scan(src, k)["status"])

    def test_variants(self):
        for source in (ROB, PARALLEL, PARALLEL.replace("a", "_pf_tmp").replace("m_pf_tmpx", "max")):
            self.assertEqual("PROVED", scan(source, 1)["status"])
        self.assertEqual("PROVED", scan((EX / "cooldown.py").read_text(), 2)["status"])

    def test_wrong_order_and_wrong_goal(self):
        for src, k in [(PARALLEL.replace("a+x", "b+x"), 1), (ROB, 2),
                       (PARALLEL.replace("a, b = b,", "a = b\n        b ="), 1)]:
            self.assertEqual("DISPROVED", scan(src, k)["status"])

    def test_bad_unpack(self):
        for src in (PARALLEL.replace("0, 0", "0, 0, 0"), PARALLEL.replace("b, max", "b, b, max")):
            with self.assertRaises(ValueError):
                scan(src, 1)
