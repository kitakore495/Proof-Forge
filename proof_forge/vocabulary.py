"""Generate hypotheses from the transition. No guessed fact is an axiom."""
import ast
from itertools import combinations

import z3

from .feedback import at
from .frontend import condition
from .ir import While
from .symbolic import term


def literal(x):
    x = z3.simplify(x)
    return x.as_long() if z3.is_int_value(x) else None


def local_facts(fn, seed):
    m = seed.model
    env = {str(x): x for x in m.state + m.inputs}
    step = tuple(zip(m.state, m.step))
    guard = next(s.condition for s in fn.body if isinstance(s, While))
    if guard.op in ("<", "<=", ">", ">="):
        a, b = guard.args
        if guard.op in ("<", "<="):
            a, b = b, a
        gap = term(a, env) - term(b, env)
        delta = literal(z3.substitute(gap, *step) - gap)
        if delta is not None:
            lower = delta + int(guard.op in ("<", ">"))
            fact = f"({a}) - ({b}) >= {lower}"
            yield "guard", fact
            # The entry need not itself be a successor.
            if a.op == "var" and "old_" + a.value in env:
                yield "entry-or-bound", f"({fact}) or {a.value} == old_{a.value}"

    moving = []
    for x, start, after in zip(m.state, m.init, m.step):
        d = literal(after - x)
        if not d:
            continue
        initial = z3.simplify(start)
        origin = str(initial) if literal(initial) is not None or initial in m.inputs else None
        moving.append((str(x), origin, d))
        if abs(d) > 1:
            size = abs(d)
            if origin is not None:
                yield "stride", f"({x} - ({origin})) % {size} == 0"
            # One input only suggests a residue. Initiation must prove it universally.
            residue = at(start, seed.report.domain.assignment).as_long() % size
            yield "residue", f"{x} % {size} == {residue}"

    for (x, x0, dx), (y, y0, dy) in combinations(moving, 2):
        if x0 is not None and y0 is not None:
            yield "balance", f"{dy} * ({x} - ({x0})) == {dx} * ({y} - ({y0}))"
        for name, d, other, start, e in [(x, dx, y, y0, dy), (y, dy, x, x0, dx)]:
            if abs(d) > 1 and start is not None and "old_" + name in env:
                size = abs(d)
                sign = 1 if d > 0 else -1
                yield "quotient", (f"{e} * ({name} // {size} - old_{name} // {size})"
                                   f" == {sign} * ({other} - ({start}))")


def clauses(text):
    node = ast.parse(text.strip(), mode="eval").body
    # Keep disjunctions intact. The unit cost is a top-level conjunct.
    def flatten(item):
        if isinstance(item, ast.BoolOp) and isinstance(item.op, ast.And):
            for child in item.values:
                yield from flatten(child)
        else:
            yield item
    for child in flatten(node):
        yield ast.unparse(child)


def vocabulary(fn, seed, external=(), *, symbolic=True):
    names = {str(x) for x in seed.model.inputs + seed.model.state}
    seen = set(clauses(seed.invariant))
    result = []
    def add(origin, text):
        for fact in clauses(text):
            if len(result) >= 64:
                break
            if fact in seen or len(fact) > 4096:
                continue
            condition(ast.parse(fact, mode="eval").body, names)
            seen.add(fact)
            result.append(dict(origin=origin, text=fact))

    if symbolic:
        for origin, text in local_facts(fn, seed):
            add(origin, text)
            if len(result) >= 48:
                break
    for origin, text in external:
        add(origin, text)
    return result
