"""Countermodel-guided interval inference on scalar, difference and scaled terms.

Only proposals are produced here. The normal induction checker rechecks the
conjunction including its affine and reference-domain assumptions.
"""
import ast
from itertools import combinations
from time import monotonic

import z3


def infer(source, names, entry, current, following, guard, ref_count):
    if len(names) > 10:
        return [], {"skipped": "dimension"}
    literals = {abs(n.value) for n in ast.walk(ast.parse(source))
                if isinstance(n, ast.Constant) and type(n.value) is int and abs(n.value) <= 10**9}
    literals = sorted(literals | {0, 1})[:10]
    levels = sorted({sign * (n + d) for n in literals for sign in (-1, 1) for d in (-1, 0, 1)})
    # Each template has an upper and lower bound chosen from the same finite lattice.
    split = len(names) - ref_count
    forms = [(i, None, 1) for i in range(split)]
    forms.extend((i, j, 1) for i, j in combinations(range(len(names)), 2) if i < split)
    for scale in (n for n in literals if n > 1):
        forms.extend((i, j, scale) for i in range(split) for j in range(split, len(names)))
    forms = forms[:48]

    def values(state):
        return [state[i] if j is None else state[i] - scale * state[j]
                for i, j, scale in forms]

    start, before, after = map(values, (entry, current, following))
    bounds = [[levels[-1], levels[0]] for _ in forms]

    def constraints(terms):
        return [cond for x, (lo, hi) in zip(terms, bounds)
                for cond in ([x >= lo] if lo is not None else []) +
                            ([x <= hi] if hi is not None else [])]

    stats = {"templates": len(forms), "models": 0}
    deadline = monotonic() + 1.5
    for induction, terms in ((False, start), (True, after)):
        while True:
            remaining = int(1000 * (deadline - monotonic()))
            if remaining < 1 or stats["models"] >= 80:
                return [], dict(stats, skipped="budget")
            solver = z3.Solver()
            solver.set(timeout=min(remaining, 300))
            if induction:
                solver.add(guard, *constraints(before))
            solver.add(z3.Not(z3.And(*constraints(terms))))
            result = solver.check()
            if result == z3.unsat:
                break
            if result != z3.sat:
                return [], dict(stats, skipped=solver.reason_unknown())
            stats["models"] += 1
            model = solver.model()
            for x, pair in zip(terms, bounds):
                v = model.eval(x, model_completion=True).as_long()
                lo, hi = pair
                if lo is not None and v < lo:
                    pair[0] = next((k for k in reversed(levels) if k <= v), None)
                if hi is not None and v > hi:
                    pair[1] = next((k for k in levels if k >= v), None)

    rules = []
    for (i, j, scale), (lo, hi) in zip(forms, bounds):
        expr = names[i]
        if j is not None:
            expr += " - " + (f"{scale} * " if scale != 1 else "") + names[j]
        if lo == hi:
            if lo is not None:
                rules.append(f"{expr} == {lo}")
            continue
        if lo is not None:
            rules.append(f"{expr} >= {lo}")
        if hi is not None:
            rules.append(f"{expr} <= {hi}")
    return rules, stats


def finite_sets(base, after, guard, cap=4):
    """Post-hoc control. Enumerate possible values, never input lists."""
    result = []
    for name in list(base)[:10]:
        value = z3.FreshInt("value")
        solver = z3.Solver()
        solver.set(timeout=100)
        solver.add(z3.Or(value == base[name], z3.And(guard, value == after[name])))
        found = []
        while len(found) <= cap:
            status = solver.check()
            if status == z3.unsat and found:
                result.append(" or ".join(f"{name} == {k}" for k in sorted(found)))
                break
            if status != z3.sat:
                break
            k = solver.model().eval(value, model_completion=True).as_long()
            found.append(k)
            solver.add(value != k)
    return result
