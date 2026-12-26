"""Controlled mechanism checks. All cases below are development fixtures."""
import json
from pathlib import Path
from time import perf_counter

from proof_forge.frontend import parse
from proof_forge.repair import repair, STRATEGIES

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def cases():
    def read(name):
        return (EXAMPLES / name).read_text(encoding="utf-8")

    guarded = read("guarded.py")
    proof = read("guarded.toml")
    yield "flat", read("tournament.py"), read("flat.toml")
    yield "missing_fact", guarded, proof
    yield "both", guarded, proof.replace('rank = "n"', 'rank = "0"')
    yield "stalled", guarded.replace("enabled = 1", "enabled = 0"), proof
    yield "delayed", "def f(n):\n    while n > 0:\n        n -= 1\n    return n", (
        proof.replace("old_n >= 0", "old_n == 5").replace('rank = "n"', 'rank = "n % 3"'))
    yield "ascending", "def f(n):\n    i = 0\n    while i < n:\n        i += 1\n    return i", (
        proof.replace("result == 0", "result == old_n")
        .replace("invariant = \"n >= 0\"", 'invariant = "n == old_n and i >= 0 and i <= n"')
        .replace('rank = "n"', 'rank = "-i"'))


def compare():
    for name, source, spec in cases():
        fn = parse(source)
        for rounds in (1, 2):
            for strategy in STRATEGIES:
                start = perf_counter()
                result, log = repair(fn, spec, strategy=strategy, rounds=rounds)
                yield dict(case=name, limit=rounds, strategy=strategy, original=log["original"],
                           verdict=result.report.verdict, search_calls=log["search_calls"],
                           actions=[r["action"] for r in log["rounds"]],
                           elapsed_ms=round(1000 * (perf_counter() - start), 2))


if __name__ == "__main__":
    for row in compare():
        print(json.dumps(row))
