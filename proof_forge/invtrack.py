"""Integer INV-track safety only. A transition is a relation, not an assignment."""
from dataclasses import dataclass
from itertools import combinations
import json
import re

import z3

from .core import query
from .repair import Budget, Stop
from .symbolic import formula


@dataclass(frozen=True)
class System:
    current: tuple
    nxt: tuple
    pre: z3.BoolRef
    trans: z3.BoolRef
    post: z3.BoolRef

    def prime(self, expr):
        return z3.substitute(expr, *zip(self.current, self.nxt, strict=True))

    def violations(self, inv):
        if not z3.is_bool(inv) or set(z3.z3util.get_vars(inv)) - set(self.current):
            raise ValueError("invariant must refer only to the current state")
        return dict(init=z3.And(self.pre, z3.Not(inv)),
                    preserve=z3.And(inv, self.trans, z3.Not(self.prime(inv))),
                    safety=z3.And(inv, z3.Not(self.post)))


def read_system(text):
    """Strictly the archived 2016 layout. Only benchmark definitions go to SMT-LIB."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if (len(lines) != 10 or lines[0] != "(set-logic LIA)" or
            lines[-2:] != ["(inv-constraint inv_fun pre_fun trans_fun post_fun)", "(check-synth)"]):
        raise ValueError("unsupported INV layout")
    names = re.findall(r"\(([a-zA-Z_]\w*) Int\)", lines[1])
    if not names or len(set(names)) != len(names):
        raise ValueError("invalid state")
    after = [n + "!" for n in names]

    def params(args):
        return "(" + " ".join(f"({n} Int)" for n in args) + ")"

    if lines[1] != f"(synth-inv inv_fun {params(names)})":
        raise ValueError("unsupported variables")
    definitions, assertions = [], []
    for i, (fun, args) in enumerate((("pre_fun", names), ("trans_fun", names + after),
                                     ("post_fun", names))):
        header, body = lines[2+2*i:4+2*i]
        if header != f"(define-fun {fun} {params(args)} Bool":
            raise ValueError("unexpected signature: " + header)
        if not re.fullmatch(r"[\w! ()+*=<>-]+", body):
            raise ValueError("unexpected body")
        depth = 1
        for c in body[:-1]:
            depth += (c == "(") - (c == ")")
            if depth < 1:
                raise ValueError("unexpected top-level form")
        if depth != 1 or not body.endswith(")"):
            raise ValueError("unbalanced definition")
        definitions.extend([header, body])
        assertions.append(f"(assert ({fun} {' '.join(args)}))")
    decls = [f"(declare-const {n} Int)" for n in names + after]
    terms = z3.parse_smt2_string("\n".join(definitions + decls + assertions))
    return System(tuple(map(z3.Int, names)), tuple(map(z3.Int, after)), *terms)


def proposal(sys, content):
    obj = json.loads(content)
    if not isinstance(obj, dict) or set(obj) != {"invariant"}:
        raise ValueError("expected one invariant")
    text = obj["invariant"]
    if not isinstance(text, str) or not 0 < len(text) <= 2048:
        raise ValueError("invalid expression")
    return formula(obj, "invariant", {str(s): s for s in sys.current})


def verify(sys, inv, ms=5000):
    tests = {"domain": query(sys.pre, ms)}
    tests.update({k: query(v, ms) for k, v in sys.violations(inv).items()})
    checks = {k: v.status for k, v in tests.items()}
    if any(s not in ("sat", "unsat") for s in checks.values()):
        status = "INCONCLUSIVE"
    elif checks["domain"] != "sat":
        status = "EMPTY"
    elif all(checks[k] == "unsat" for k in ("init", "preserve", "safety")):
        status = "SAFE"
    else:
        status = "UNKNOWN"
    return dict(status=status, checks=checks, invariant=inv.sexpr())


def atoms(expr):
    if z3.is_and(expr):
        for child in expr.children():
            yield from atoms(child)
    else:
        yield expr


def templates(sys):
    yield sys.post
    yield from atoms(sys.pre)
    constants = sorted({0, 1, *map(int, re.findall(r"\b\d+\b", sys.trans.sexpr()))})[:8]
    for x in sys.current:
        for k in constants:
            yield x <= k
            yield x >= k
    for x, y in combinations(sys.current, 2):
        for diff in (-1, 0, 1):
            yield x - y <= diff
            yield x - y >= diff


def search(sys, extra=None, ms=5000, *, affine=False):
    budget = Budget(ms)
    linear = []
    stopped = None
    pool = list(templates(sys))
    if affine:
        from .affine import system_candidates
        try:
            predicates, linear = system_candidates(sys, budget.check)
            pool.extend(predicates)
        except Stop as exc:
            stopped = str(exc)
    if extra is not None:
        pool.extend(atoms(extra))
    pool = list({v.sexpr(): v for v in pool}.values())
    size = len(pool)
    try:
        for step in (False, True):
            while pool:
                base = z3.And(sys.trans, *pool) if step else sys.pre
                targets = [sys.prime(v) for v in pool] if step else pool
                model = budget.check(z3.And(base, z3.Not(z3.And(*targets))))
                if model is None:
                    break
                keep = [c for c, t in zip(pool, targets)
                        if not z3.is_false(model.eval(t, model_completion=True))]
                if len(keep) == len(pool):
                    raise RuntimeError("no violated predicate")
                pool = keep
    except Stop as exc:
        stopped = str(exc)
    result = verify(sys, z3.And(*pool) if pool else z3.BoolVal(True), ms)
    if affine:
        result["affine"] = linear
    return dict(result, initial=size, kept=len(pool), stopped=stopped, calls=budget.calls)
