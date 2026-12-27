"""Concrete refutations of invariant candidates, scoped to a fixed loop and rank."""
import ast
from dataclasses import dataclass

import z3
from z3.z3util import get_vars

from .feedback import at, state, state_inputs
from .frontend import condition
from .interpreter import evaluate


@dataclass(frozen=True)
class Sample:
    obligation: str
    before: dict
    after: dict | None


def checked_sample(loop, name, values):
    """Check the original VC before projecting its model into concrete environments."""
    bad = z3.Not(loop.obligations()[name])
    if (not isinstance(values, dict) or set(values) != {str(v) for v in get_vars(bad)}
            or any(type(v) is not int for v in values.values())
            or not z3.is_true(at(bad, values))):
        raise ValueError("invalid obligation witness")
    frozen = state_inputs(loop, values)
    current = loop.init if name == "init" else loop.state
    before = {**frozen, **state(loop, current, values)}
    after = {**frozen, **state(loop, loop.step, values)} if name == "preserve" else None
    return Sample(name, before, after)


class Filter:
    """Reuse only witnesses with identical semantics except for the invariant."""
    def __init__(self, loop):
        self.loop = loop
        self.names = {str(v) for v in loop.inputs + loop.state}
        self.samples = []

    def add(self, loop, name, values):
        for field in ("inputs", "state", "pre", "init", "guard", "step", "post", "rank"):
            a, b = getattr(loop, field), getattr(self.loop, field)
            if isinstance(a, tuple):
                if len(a) != len(b) or any(not z3.eq(x, y) for x, y in zip(a, b)):
                    raise ValueError("different transition")
            elif not z3.eq(a, b):
                raise ValueError("different loop or rank")
        self.samples.append(checked_sample(loop, name, values))

    def reject(self, text):
        """Return a witness index or None. Passing gives no proof whatsoever."""
        try:
            expr = condition(ast.parse(text.strip(), mode="eval").body, self.names)
            for i, sample in enumerate(self.samples):
                holds = evaluate(expr, sample.before)
                if sample.obligation == "init":
                    violation = not holds
                elif sample.obligation == "preserve":
                    violation = holds and not evaluate(expr, sample.after)
                else:
                    # Exit and ranking violations are independent of the invariant
                    # once the fixed bad state is admitted by the new antecedent.
                    violation = holds
                if violation:
                    return i
        except (SyntaxError, ValueError, RecursionError, KeyError, ArithmeticError):
            # Leave unsupported proposals to the regular parser and checker.
            return None
        return None
