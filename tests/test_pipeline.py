import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from proof_forge.pipeline import analyze
from proof_forge.check_cli import explain
from proof_forge.frontend import parse
from proof_forge.core import verify
from proof_forge.symbolic import build

ROOT = Path(__file__).resolve().parents[1] / "examples"


def read(name):
    return (ROOT / name).read_text(encoding="utf8")


def run(name, spec=None, **kwargs):
    return analyze(read(name + ".py"), read((spec or name) + ".toml"), **kwargs)


def cli(*args):
    return subprocess.run([sys.executable, "-m", "proof_forge", "check", *args],
                          capture_output=True, encoding="utf8", timeout=25)


class CheckTests(unittest.TestCase):
    def test_offline_default(self):
        with patch("proof_forge.provider.configured_key", side_effect=AssertionError):
            data = run("rotate")
        self.assertEqual(data["status"], "UNKNOWN")
        self.assertEqual(data["evidence"]["status"], "NO_WITNESS")
        self.assertIn("未确认可达", explain(data))

    def test_local_first(self):
        with patch("proof_forge.provider.configured_key", side_effect=AssertionError):
            self.assertEqual(run("halve", deepseek=True)["status"], "PROVED")
            self.assertEqual(run("round_up", deepseek=True)["selected"]["method"], "direct")
            data = run("tournament_bug", "tournament_contract", deepseek=True)
            self.assertEqual(data["status"], "DISPROVED")
            self.assertEqual(data["evidence"]["inputs"], (3,))
            self.assertEqual(data["evidence"]["actual"], 1)
            self.assertNotIn("proof", data)

    def test_manual_repairs(self):
        self.assertEqual(run("clock", "clock_weak")["selected"]["method"], "supplied+stride")
        self.assertEqual(run("tournament", "flat")["selected"]["method"], "supplied+rank")

    def test_direct_bad_and_empty(self):
        source = "def f(x):\n    return x"
        text = '[contract]\nrequires="old_x >= 0"\nensures="result == old_x + 1"'
        self.assertEqual(analyze(source, text)["status"], "DISPROVED")
        impossible = text.replace("old_x >= 0", "old_x != old_x")
        self.assertEqual(analyze(source, impossible)["status"], "INVALID_SPEC")

    def test_local_model_and_stride(self):
        current = run("stairs", candidates=read("stairs_candidates.json"))
        self.assertEqual(current["selected"]["method"], "compose")
        self.assertEqual(current["status"], "PROVED")
        data = run("stairs", candidates=read("stairs_candidates.json"), classic=True)
        self.assertEqual(data["selected"]["method"], "candidate#1+stride")
        self.assertEqual(verify(build(parse(read("stairs.py")), data["proof"])).verdict, "PROVED")

    def test_one_call_strips_comments_and_hints(self):
        answer = dict(content=json.dumps(json.loads(read("rotate_candidates.json"))[0]),
                      usage={"total_tokens": 99}, model="fixture")
        spec = read("rotate.toml") + '\n[proof]\ninvariant="n >= 0 # PRIVATE"\nrank="n"'
        with patch("proof_forge.provider.configured_key", return_value="dummy"), \
                patch("proof_forge.provider.request", return_value=answer) as request:
            result = analyze("# PRIVATE\n" + read("rotate.py"), spec, deepseek=True)
            self.assertEqual(request.call_count, 1)
            self.assertNotIn("PRIVATE", request.call_args.args[0])
            self.assertNotIn("[proof]", request.call_args.args[0])
            self.assertEqual(result["status"], "PROVED")
            self.assertEqual(result["usage"]["total_tokens"], 99)
            self.assertNotIn("dummy", json.dumps(result))

    def test_invalid_never_runs(self):
        data = run("rotate", candidates='[{"rank":"n","invariant":"bad()"},{"rank":"n","ensures":"True"}]')
        self.assertEqual(data["status"], "UNKNOWN")
        self.assertEqual([s["status"] for s in data["steps"][-2:]], ["INVALID", "INVALID"])

    def test_server_failure(self):
        with patch("proof_forge.provider.configured_key", return_value="dummy"), \
                patch("proof_forge.provider.request", side_effect=TimeoutError("dummy")):
            result = run("rotate", deepseek=True)
            self.assertEqual(result["status"], "UNKNOWN")
            self.assertEqual(result["steps"][-1]["status"], "PROVIDER_ERROR")
            self.assertNotIn("dummy", json.dumps(result))

    def test_cli_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, proof = Path(tmp) / "r.json", Path(tmp) / "r.toml"
            args = [ROOT / "halve.py", "--json", out, "--save-proof", proof]
            self.assertEqual(cli(*args).returncode, 0)
            self.assertEqual(json.loads(out.read_text(encoding="utf8"))["status"], "PROVED")
            self.assertEqual(cli(*args).returncode, 2)
            self.assertEqual(cli(ROOT / "halve.py", "--spec", proof).returncode, 0)
            proof2 = Path(tmp) / "never.toml"
            r = cli(ROOT / "rotate.py", "--budget-ms", "1", "--save-proof", proof2)
            self.assertEqual(r.returncode, 1)
            self.assertIn("UNKNOWN", r.stdout)
            self.assertFalse(proof2.exists())

    def test_untrusted_input(self):
        with self.assertRaises(ValueError):
            analyze("def f(n):\n    return eval(n)", read("rotate.toml"))
        self.assertEqual(cli(ROOT / "clock.py").returncode, 2)
        self.assertEqual(cli(ROOT / "halve.py", "--deepseek", "--candidates", "x").returncode, 2)
