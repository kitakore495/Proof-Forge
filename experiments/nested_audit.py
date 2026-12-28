"""Enumerate trusted skewed scans and deliberate boundary errors."""
from itertools import combinations, product
import json

from experiments.coordinate_review import CASES, SPEC, source
from experiments.nested_review import GOALS, variants
from proof_forge.nested import Model, analyze, parse


def audit(case):
    src = source(case)
    model = Model(parse(src, SPEC))
    r = analyze(src, SPEC, 0)
    scope = {}
    exec(compile(src, "<fixture>", "exec"), scope)
    count = 0
    for n in range(6):
        for xs in product((-1, 0, 1), repeat=n):
            for target in range(-2, 3):
                valid = [[i, j] for i, j in combinations(range(n), 2) if xs[j]-xs[i] == target]
                answer = scope["find"](list(xs), target)
                got, _ = model.concrete(xs, dict(target=target))
                good = answer in valid if valid else answer == []
                if not good or got != answer:
                    raise AssertionError((case, xs, target, answer, got, valid))
                count += 1
    return dict(case=case, checks=count, status=r["status"], policy=r.get("policy"))


def boundaries():
    for name in GOALS:
        _, src, spec = list(variants(name))[1]
        for label, delta in [("missing_last", "-1"), ("overshoot", "+1")]:
            changed = src.replace("len(xs)", "len(xs)"+delta)
            result = analyze(changed, spec, 4)
            if result["status"] != ("UNKNOWN" if delta == "+1" else "DISPROVED"):
                raise AssertionError((name, label, result))
            yield dict(case=name, mutation=label, result=result)


if __name__ == "__main__":
    for case in CASES:
        print(json.dumps(audit(case)), flush=True)
    for row in boundaries():
        print(json.dumps(row), flush=True)
