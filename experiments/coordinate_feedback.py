"""Matched second attempts after a failed proposal. No external source inputs."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import z3 as z

from experiments.coordinate_review import CASES, SPEC, prompt, proposal, source
from proof_forge.nested import Model, parse, solve
from proof_forge.projection import aligned
from proof_forge.provider import configured_key, request


def check(model, case, row):
    if "content" not in row:
        return "unavailable", ""
    try:
        claim = model.coverage(proposal(case, row))
    except (ValueError, KeyError, SyntaxError, TypeError, RecursionError):
        return "invalid", "Rejected: use only i,j,n and the specified arithmetic."
    solver = z.Solver()
    solver.set(timeout=1000)
    solver.add(z.Not(claim))
    status = str(solver.check())
    if status != "sat":
        return status, ""
    m = solver.model()
    vals = [m.eval(x, model_completion=True) for x in (model.i, model.j, model.n)]
    return status, "Your map failed for i={}, j={}, n={}.".format(*vals)


def read(path):
    records = {}
    for row in map(json.loads, path.read_text(encoding="utf-8-sig").splitlines()):
        key = row["case"], row.get("arm", "first")
        if key in records:
            raise ValueError("duplicate record")
        records[key] = row
    return records


def review(first, retries, capture=None):
    key = configured_key() if capture else None
    if capture and not key:
        raise ValueError("missing provider")
    for k, case in enumerate(CASES):
        model = Model(parse(source(case), SPEC))
        if any(solve(c) != "unsat" for _, c in model.safety()):
            raise ValueError(case)
        original = first[case, "first"]
        status, diagnostic = check(model, case, original)
        result = dict(case=case, first=status, projected=solve(aligned(model)))
        if status in ("sat", "invalid"):
            arms = ("retry", "feedback")
            for arm in (arms if k % 2 else reversed(arms)):
                msg = (prompt(case) + "\nFailed proposal: " + original["content"] +
                       "\nDerive the inverse of both returned indices. Give a corrected answer.")
                if arm == "feedback":
                    msg += "\n" + retries.get((case, arm), {}).get("diagnostic", diagnostic)
                digest = sha256(msg.encode()).hexdigest()
                if capture:
                    row = dict(case=case, arm=arm, prompt_hash=digest, diagnostic=diagnostic)
                    try:
                        row.update(request(msg, key, temperature=0, timeout=30))
                    except (OSError, ValueError, LookupError, TypeError) as exc:
                        row.update(error=type(exc).__name__)
                    print(json.dumps(row), file=capture, flush=True)
                else:
                    row = retries.get((case, arm), {})
                    if row.get("prompt_hash") != digest:
                        result[arm] = "unmatched"
                        continue
                result[arm] = check(model, case, dict(row, digest=original["digest"]))[0]
        yield result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("first", type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--capture", type=Path)
    group.add_argument("--replay", type=Path)
    args = parser.parse_args()
    first = read(args.first)
    if args.capture:
        with args.capture.open("x", encoding="utf8") as f:
            for row in review(first, {}, f):
                print(json.dumps(row), flush=True)
    else:
        for row in review(first, read(args.replay)):
            print(json.dumps(row), flush=True)
