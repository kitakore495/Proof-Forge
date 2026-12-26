"""Exploratory only. Keep the original baseline and model scores separate."""
import ast
from dataclasses import replace
from itertools import combinations
import json
from pathlib import Path

import z3

from experiments.leetcode_review import audit, digest
from experiments.leetcode_suite import controls, tasks
from proof_forge.core import verify
from proof_forge.frontend import parse
from proof_forge.synthesis import attempt


def expand(text):
    """Split one side-effect-free conditional into two logical cases."""
    expr = ast.parse(text, mode="eval")
    nodes = [x for x in ast.walk(expr) if isinstance(x, ast.IfExp)]
    if not nodes:
        return text
    if len(nodes) != 1:
        raise ValueError("only a single conditional is supported")
    node, = nodes

    class Select(ast.NodeTransformer):
        def __init__(self, field):
            self.field = field

        def visit_IfExp(self, item):
            return getattr(item, self.field)

    test = ast.unparse(node.test)
    yes, no = (ast.unparse(Select(k).visit(ast.parse(text, mode="eval"))) for k in ("body", "orelse"))
    return f"(({test}) and ({yes})) or (not ({test}) and ({no}))"


def strengthenings(model):
    # If rank drops by d from a nonnegative value, the next rank is >= -d.
    # This is only a proposal: initiation and preservation are rechecked.
    after = z3.substitute(model.rank, *zip(model.state, model.step))
    drop = z3.simplify(model.rank - after)
    floor = model.rank >= -drop if z3.is_int_value(drop) and drop.as_long() > 0 else z3.BoolVal(True)

    # Two variables with constant increments have proportional displacement
    # from their symbolic initializers, even with piecewise initialization.
    moving = []
    for x, start, step in zip(model.state, model.init, model.step):
        delta = z3.simplify(step-x)
        if z3.is_int_value(delta) and delta.as_long():
            moving.append((x-start, delta.as_long()))
    offsets = [b * x == a * y for (x, a), (y, b) in combinations(moving, 2)]
    return floor, offsets


def ablate(t, row, candidate):
    fn = parse(t.source)
    seed = row["result"]["selected"]
    base = attempt(fn, t.spec, seed["invariant"], seed["rank"], 1000).model
    extra = attempt(fn, t.spec, expand(candidate["invariant"]), candidate["rank"], 1000).model
    floor, offsets = strengthenings(base)
    results = {}
    for arm, model, facts in [
        ("normalized", extra, []),
        ("base_floor", base, [floor]),
        ("merged", base, [extra.invariant]),
        ("merged_floor", base, [extra.invariant, floor]),
        ("symbolic_offsets", base, offsets),
        ("symbolic_offsets_floor", base, [*offsets, floor]),
    ]:
        trial = replace(model, invariant=z3.And(model.invariant, *facts))
        report = verify(trial, 1000)
        results[arm] = dict(status=report.verdict,
                            checks={k: c.status for k, c in report.checks.items()})
    return dict(floor=str(floor), offsets=list(map(str, offsets)), arms=results)


if __name__ == "__main__":
    lookup = {t.key: t for t in (*tasks(), *controls())}
    rows = {}
    for line in Path(__file__).with_name("leetcode_proposals.jsonl").read_text(encoding="utf8").splitlines():
        data = json.loads(line)
        t = lookup[data["key"]]
        if digest(t) != data["digest"]:
            raise ValueError("case changed")
        if t.key not in rows:
            rows[t.key] = audit(t)
        print(json.dumps(dict(key=t.key, mode=data["mode"],
                              **ablate(t, rows[t.key], data["candidate"]))))
