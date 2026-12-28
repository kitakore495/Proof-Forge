"""Mechanism study, not independent new tasks. Keep every generated variant."""
from itertools import product
import json

from proof_forge.positions import analyze
from proof_forge.recheck import identity

KEYS = {"raw": "{v}", "offset": "{v} - {p}", "bucket": "{v} % 7"}
QUERIES = {"sum": "target - key", "delta": "key - target"}


def generate():
    for key, lookup, distance, policy in product(KEYS, QUERIES, ("near", "far"), ("first", "last")):
        expr = KEYS[key]
        a = expr.format(v="left", p="i")
        b = expr.format(v="right", p="j")
        pair = f"({a}) + ({b})" if lookup == "sum" else f"({b}) - ({a})"
        op = "<=" if distance == "near" else ">="
        spec = f'[positions]\nwhen="{pair} == target and j - i {op} limit"\nresult="pair"'
        write = "seen[key] = tick"
        if policy == "first":
            write = "if key not in seen:\n            " + write
        src = f"""def find(xs, target, limit):
    seen = {{}}
    for tick, value in enumerate(xs):
        key = {expr.format(v="value", p="tick")}
        probe = {QUERIES[lookup]}
        if probe in seen and tick - seen[probe] {op} limit:
            return [seen[probe], tick]
        {write}
    return []
"""
        yield (key, lookup, distance, policy), src, spec


def review():
    for (key, lookup, distance, policy), src, spec in generate():
        r = analyze(src, spec, 5)
        first = r["steps"][0]
        aligned = (distance == "near") == (policy == "last")
        if not aligned and r["status"] == "PROVED":
            raise AssertionError((key, lookup, distance, policy))
        yield dict(key=key, lookup=lookup, distance=distance, update=policy,
                   identity=identity(src, spec), aligned=aligned, weak=first["status"],
                   status=r["status"], policy=r.get("policy"), steps=r["steps"],
                   evidence=r.get("evidence"))


if __name__ == "__main__":
    for row in review():
        print(json.dumps(row), flush=True)
