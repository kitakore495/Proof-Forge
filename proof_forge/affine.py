"""Infer affine equalities with integer elimination and SMT countermodels.

A row (a1,...,an,b) represents a1*x1 + ... + an*xn + b == 0.
The rows span all equalities shared by the sampled points. Solver witnesses
are points in an abstraction and need not be reachable program states.
"""
from math import gcd

import z3


def normalize(row):
    divisor = gcd(*row)
    if not divisor:
        raise ValueError("dependent equation")
    if next(k for k in row if k) < 0:
        divisor = -divisor
    return tuple(k // divisor for k in row)


def include(rows, point):
    """Intersect the row space with the kernel of evaluation at one point."""
    values = [sum(a * b for a, b in zip(row, (*point, 1), strict=True)) for row in rows]
    pivot = next((i for i, v in enumerate(values) if v), None)
    if pivot is None:
        raise ValueError("point does not refute the current equations")
    return [normalize(tuple(values[pivot] * a - values[i] * b
                            for a, b in zip(row, rows[pivot], strict=True)))
            for i, row in enumerate(rows) if i != pivot]


def equations(rows, terms):
    return [sum((k * x for k, x in zip(row[:-1], terms, strict=True) if k),
                z3.IntVal(row[-1])) == 0 for row in rows]


def render(row, terms):
    parts = []
    for k, x in zip(row[:-1], terms, strict=True):
        if not k:
            continue
        sign = (" - " if k < 0 else " + ") if parts else ("-" if k < 0 else "")
        factor = "" if abs(k) == 1 else f"{abs(k)} * "
        parts.append(sign + factor + x.decl().name())
    return "".join(parts) + f" == {-row[-1]}"


def infer_rows(current, pre, entry, transition, after, check):
    """check returns a model for SAT, None for UNSAT and raises on unknown."""
    n = len(current)
    if n > 32:
        return []
    first = check(pre)
    if first is None:
        return []

    def point(model, terms):
        return tuple(model.eval(x, model_completion=True).as_long() for x in terms)

    origin = point(first, entry)
    rows = [tuple(int(i == j) for j in range(n)) + (-origin[i],) for i in range(n)]
    # Weakening to include successors cannot invalidate initiation.
    for step in (False, True):
        terms = after if step else entry
        while rows:
            base = z3.And(transition, *equations(rows, current)) if step else pre
            witness = check(z3.And(base, z3.Not(z3.And(*equations(rows, terms)))))
            if witness is None:
                break
            rows = include(rows, point(witness, terms))
    return rows


def loop_candidates(model, check):
    symbols = model.state + model.inputs
    rows = infer_rows(symbols, model.pre, model.init + model.inputs,
                      z3.And(model.pre, model.guard), model.step + model.inputs, check)
    return [render(row, symbols) for row in rows]


def system_candidates(sys, check):
    rows = infer_rows(sys.current, sys.pre, sys.current, sys.trans, sys.nxt, check)
    return equations(rows, sys.current), [render(row, sys.current) for row in rows]
