"""Single-loop verification over a trusted, total integer transition.

Inputs are immutable symbols. The precondition must refer only to inputs.
The initializer and step are simultaneous assignments to all state variables.
"""
from dataclasses import dataclass
from typing import Callable

import z3
from z3.z3util import get_vars


@dataclass(frozen=True)
class Direct:
    pre: z3.BoolRef
    post: z3.BoolRef

    def obligations(self):
        return {"return": z3.Implies(self.pre, self.post)}


@dataclass(frozen=True)
class Loop:
    inputs: tuple[z3.ArithRef, ...]
    state: tuple[z3.ArithRef, ...]
    pre: z3.BoolRef
    init: tuple[z3.ArithRef, ...]
    guard: z3.BoolRef
    step: tuple[z3.ArithRef, ...]
    post: z3.BoolRef
    invariant: z3.BoolRef
    rank: z3.ArithRef

    def validate(self):
        symbols = self.inputs + self.state
        if not self.state or len(set(symbols)) != len(symbols):
            raise ValueError("State required; input and state symbols must be distinct")
        if not all(z3.is_int(x) and z3.is_const(x) and not z3.is_int_value(x)
                   for x in symbols):
            raise ValueError("Expected integer symbols")
        if len(self.state) != len(self.init) or len(self.state) != len(self.step):
            raise ValueError("Every state variable needs an initial and next value")
        if not all(z3.is_bool(e) for e in (self.pre, self.guard, self.post, self.invariant)):
            raise ValueError("Predicates must be Z3 Booleans")
        if not all(z3.is_int(e) for e in (*self.init, *self.step, self.rank)):
            raise ValueError("Transition and rank must be integer expressions")
        for expr in (self.pre, *self.init):
            if set(get_vars(expr)) - set(self.inputs):
                raise ValueError("Precondition and initialization may use only inputs")
        for expr in (self.guard, self.post, self.invariant, self.rank, *self.step):
            if set(get_vars(expr)) - set(symbols):
                raise ValueError("Undeclared symbol")

    def obligations(self) -> dict[str, z3.BoolRef]:
        self.validate()
        return self.conditions_for(self.invariant)

    def conditions_for(self, invariant):
        """Shared VC schema. Only obligations() admits a loop for verification."""
        def at(expr, values):
            return z3.substitute(expr, *zip(self.state, values))

        head = z3.And(self.pre, invariant)
        active = z3.And(head, self.guard)
        return {
            "init": z3.Implies(self.pre, at(invariant, self.init)),
            "preserve": z3.Implies(active, at(invariant, self.step)),
            "exit": z3.Implies(z3.And(head, z3.Not(self.guard)), self.post),
            "lower_bound": z3.Implies(active, self.rank >= 0),
            "decrease": z3.Implies(active, at(self.rank, self.step) < self.rank),
        }


@dataclass(frozen=True)
class Check:
    status: str
    detail: str = ""
    assignment: dict[str, int] | None = None
    reused_from: int | None = None


def query(formula: z3.BoolRef, timeout_ms: int) -> Check:
    solver = z3.Solver()
    solver.set(timeout=timeout_ms)
    solver.add(formula)
    result = solver.check()
    if result == z3.unknown:
        reason = solver.reason_unknown()
        return Check("timeout" if "timeout" in reason.lower() else "unknown", reason)
    if result == z3.sat:
        model = solver.model()
        variables = sorted(get_vars(formula), key=str)
        values = {v.decl().name(): model.eval(v, model_completion=True).as_long()
                  for v in variables}
        return Check("sat", ", ".join(f"{k}={v}" for k, v in values.items()), values)
    return Check("unsat")


@dataclass(frozen=True)
class Report:
    domain: Check
    checks: dict[str, Check]

    def proved(self, *keys):
        return self.domain.status == "sat" and all(
            k in self.checks and self.checks[k].status == "unsat" for k in keys
        )

    @property
    def partial(self):
        if "return" in self.checks:
            return self.proved("return")
        return self.proved("init", "preserve", "exit")

    @property
    def termination(self):
        if "return" in self.checks:
            # Straight-line blocks contain only total expressions and finite branches.
            return self.domain.status == "sat"
        # The rank proof relies on the invariant being inductive too.
        return self.proved("init", "preserve", "lower_bound", "decrease")

    @property
    def verdict(self):
        if self.domain.status == "unsat":
            return "INVALID_SPEC"
        return "PROVED" if self.partial and self.termination else "UNKNOWN"


def verify(loop: Loop | Direct, timeout_ms: int = 5000,
           solve: Callable[[z3.BoolRef, int], Check] = query, *, vc_solver=None) -> Report:
    if timeout_ms <= 0:
        raise ValueError("timeout_ms must be positive")
    obligations = loop.obligations()
    domain = solve(loop.pre, timeout_ms)
    if domain.status != "sat":
        return Report(domain, {})
    # Free symbols give an existential search for a violation of each VC.
    check = vc_solver or solve
    checks = {key: check(z3.Not(vc), timeout_ms) for key, vc in obligations.items()}
    return Report(domain, checks)
