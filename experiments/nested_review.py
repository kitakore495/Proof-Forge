"""Matched programs under identical contracts. Only project fixtures execute."""
from itertools import product
import json
import re

from experiments.interval_review import example
from experiments.position_audit import oracle
from proof_forge.check_cli import bounded


GOALS = {
    "find_pair": ("target", "x + xs[b] == target", "[a, b]", "[]"),
    "recent_event": ("window", "xs[b] == x and b - a <= window", "True", "False"),
    "spaced_event": ("gap", "xs[b] == x and b - a >= gap", "[a, b]", "[]"),
    "gap_exists": ("delta", "x - xs[b] == delta or xs[b] - x == delta", "True", "False"),
    "drift": ("", "xs[b] - x == b - a", "[a, b]", "[]"),
    "slot_collision": ("", "(xs[b] - x) % 16 == 0", "[a, b]", "[]"),
    "all_distinct": ("", "xs[b] == x", "False", "True"),
}


def variants(name):
    src, spec = example(name)
    arg, test, answer, miss = GOALS[name]
    suffix = ", " + arg if arg else ""
    lower = "a" if name == "gap_exists" else "a+1"
    upper = "b+1" if name == "gap_exists" else "b"
    yield "map", src, spec
    yield "forward", f"""def decision(xs{suffix}):
    for a, x in enumerate(xs):
        for b in range({lower}, len(xs)):
            if {test}:
                return {answer}
    return {miss}
""", spec
    other = re.sub(r"\bx\b", "xs[a]", test)
    yield "backward", f"""def decision(xs{suffix}):
    for b in range(len(xs)):
        for a in range({upper}):
            if {other}:
                return {answer}
    return {miss}
""", spec


def audit(name, source):
    scope = {}
    exec(compile(source, "<trusted>", "exec"), scope)
    f = next(v for k, v in scope.items() if k != "__builtins__")
    count = 0
    for n in range(5):
        for xs in product((-16, -1, 0, 1, 16), repeat=n):
            for k in (range(-2, 4) if GOALS[name][0] else [None]):
                want = oracle(name, xs, k)
                got = f(list(xs), k) if k is not None else f(list(xs))
                if type(want) is bool:
                    correct = got is want
                else:
                    correct = got in want if want else got == []
                if not correct:
                    raise AssertionError((name, xs, k, got, want))
                count += 1
    return count


if __name__ == "__main__":
    for name in GOALS:
        for mode, src, spec in variants(name):
            job = dict(source=src, spec=spec, candidates=None, deepseek=False, bound=5, budget_ms=15000)
            r = bounded(job)
            if r["status"] == "PROVED":
                check = bounded(dict(job, recheck=json.dumps(r)))
                if check.get("replay_kind") != "target":
                    raise AssertionError(check)
                r["native_checks"] = audit(name, src)
            print(json.dumps(dict(name=name, mode=mode, result=r)), flush=True)
