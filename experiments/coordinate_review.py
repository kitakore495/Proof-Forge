"""Frozen coordinate study. Only the generated fixtures below may be sent."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter

from proof_forge.nested import DIRECT, Model, parse, solve
from proof_forge.provider import configured_key, request


CASES = {
    "start_gap": ("range(n)", "range(1,n-a)", "a", "a+b"),
    "end_gap": ("range(n)", "range(1,a+1)", "a-b", "a"),
    "mirror": ("range(n)", "range(a)", "n-1-a", "n-1-b"),
    "origin": ("range(1,n+1)", "range(a+1,n+1)", "a-1", "b-1"),
    "shift": ("range(n)", "range(2*a+1,n+a)", "a", "b-a"),
    "stride": ("range(2*n)", "range(a//2+1,n)", "a//2", "b"),
    "fold": ("range(n)", "range(a+1,n)", "a", "n+a-b"),
    "stagger": ("range(n)", "range(a+1+(a%3),n+(a%3))", "a", "b-a%3"),
    "diamond": ("range(n)", "range(3*a+2,2*n+a)", "a", "(b-a)//2"),
    "block": ("range(n)", "range(2*a+2,2*n)", "a", "b//2"),
}
SPEC = '[positions]\nwhen="right - left == target"\nresult="pair"'


def source(case):
    a, b, left, right = CASES[case]
    return f"""def find(xs, target):
    n = len(xs)
    for a in {a}:
        for b in {b}:
            if xs[{right}] - xs[{left}] == target:
                return [{left}, {right}]
    return []
"""


def prompt(case):
    return ("For every 0 <= i < j < n give one expression for each loop coordinate a,b "
            "to visit [i,j]. Use only i,j,n and Python integer +,-, multiplication by constants, "
            "// and % by positive literals. No calls. Only JSON with string fields a and b.\n"
            + source(case))


def digest(case):
    return sha256(prompt(case).encode()).hexdigest()


def capture(path):
    key = configured_key()
    if not key:
        raise ValueError("provider unavailable")
    with path.open("x", encoding="utf8") as f:
        for k in CASES:
            row = dict(case=k, digest=digest(k))
            try:
                row.update(request(prompt(k), key, temperature=0, timeout=30))
            except (OSError, ValueError, LookupError, TypeError) as exc:
                row.update(error=type(exc).__name__)
            print(json.dumps(row), file=f, flush=True)
            print(k, row.get("error", "received"), flush=True)
            if row.get("error"):
                break


def proposal(case, row):
    if row.get("digest") != digest(case):
        raise ValueError("stale answer")
    obj = json.loads(row["content"])
    if set(obj) != {"a", "b"} or any(type(x) is not str or len(x) > 128 for x in obj.values()):
        raise ValueError("invalid coordinate map")
    return [(obj["a"], obj["b"])]


def linear(model):
    # Invert the two returned affine addresses using finite differences.
    # This is a conjecture even on non-affine expressions. The VC checks it.
    import z3 as z
    def point(a, b, n):
        out = model.visit(*map(z.IntVal, (a, b, n)))[-1]
        return [z.simplify(x).as_long() for x in out]
    c = point(0, 0, 0)
    def diff(*p):
        return [x-y for x, y in zip(point(*p), c)]
    x, y = diff(1, 0, 0)
    t, w = diff(0, 1, 0)
    d = x*w-y*t
    if not d:
        return []
    m, l = diff(0, 0, 1)
    p, q = f"(i-({m})*n-({c[0]}))", f"(j-({l})*n-({c[1]}))"
    sign = 1 if d > 0 else -1
    return [(f"({sign*w}*{p} - ({sign*t})*{q})//{abs(d)}",
             f"({sign*x}*{q} - ({sign*y})*{p})//{abs(d)}")]


def review(archive):
    for case in CASES:
        model = Model(parse(source(case), SPEC))
        row = dict(case=case, digest=digest(case))
        row["base"] = {k: solve(c) for k, c in model.safety()}
        if set(row["base"].values()) != {"unsat"}:
            raise ValueError(case)
        for label, maps in (("direct", DIRECT), ("linear", linear(model)), ("quantified", None)):
            start = perf_counter()
            row[label] = solve(model.coverage(maps)) if maps != [] else "no_map"
            row[label+"_ms"] = round(1000*(perf_counter()-start))
        if case in archive and "content" in archive[case]:
            try:
                row["model"] = solve(model.coverage(proposal(case, archive[case])))
            except (TypeError, ValueError, SyntaxError, RecursionError, KeyError):
                row["model"] = "invalid"
        yield row


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--capture", type=Path)
    group.add_argument("--replay", type=Path)
    args = parser.parse_args()
    if args.capture:
        capture(args.capture)
    else:
        archive = {}
        if args.replay:
            for item in map(json.loads, args.replay.read_text(encoding="utf-8-sig").splitlines()):
                if item["case"] in archive:
                    raise ValueError("duplicate answer")
                archive[item["case"]] = item
        for row in review(archive):
            print(json.dumps(row), flush=True)
