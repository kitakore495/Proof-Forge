"""Local countermodels, scoped to a single offline search. Never prove by sampling."""
from dataclasses import dataclass, field

import z3
from z3.z3util import get_vars

from .core import Check, Loop, query


def at(expr, values):
    pairs = [(x, z3.IntVal(values.get(x.decl().name(), 0))) for x in get_vars(expr)]
    return z3.simplify(z3.substitute(expr, *pairs)) if pairs else z3.simplify(expr)


def state(loop, exprs, values):
    return {x.decl().name(): at(e, values).as_long()
            for x, e in zip(loop.state, exprs, strict=True)}


ADVICE = {
    "init": "不变量必须覆盖这个合法初态",
    "preserve": "若包含前态，也必须包含执行一轮后的状态",
    "exit": "该退出状态违反目标。检查可达性与缺失的变量关系",
    "lower_bound": "在允许进入循环的状态上，度量必须非负",
    "decrease": "若包含此前态，执行一轮后度量必须严格下降",
}


def describe(loop, report):
    """Translate a failed VC into a typed sample, with no reachability claim."""
    result = []
    for name, check in report.checks.items():
        if check.status == "unsat":
            continue
        event = {"obligation": name, "status": check.status}
        result.append(event)
        if check.status != "sat" or check.assignment is None or not isinstance(loop, Loop):
            event["detail"] = check.detail
            continue
        values = check.assignment
        event.update(kind="local", advice=ADVICE[name], reused_from=check.reused_from,
                     inputs=state_inputs(loop, values),
                     before=state(loop, loop.init if name == "init" else loop.state, values))
        if name in ("preserve", "decrease"):
            event["after"] = state(loop, loop.step, values)
        if name in ("lower_bound", "decrease"):
            event["rank_before"] = at(loop.rank, values).as_long()
        if name == "decrease":
            nxt = z3.substitute(loop.rank, *zip(loop.state, loop.step, strict=True))
            event["rank_after"] = at(nxt, values).as_long()
    return result


def state_inputs(loop, values):
    return {x.decl().name(): values.get(x.decl().name(), 0) for x in loop.inputs}


@dataclass
class Session:
    reuse: bool = False
    calls: int = 0
    hits: int = 0
    rounds: list = field(default_factory=list)
    samples: list = field(default_factory=list)

    def solve(self, formula, timeout_ms):
        # Re-evaluate the *new* query, including its antecedent. An old state
        # excluded by a repaired invariant cannot refute the new implication.
        if self.reuse and self.samples:
            variables = sorted(get_vars(formula), key=str)
            for index, values in self.samples:
                if z3.is_true(at(formula, values)):
                    binding = {v.decl().name(): values.get(v.decl().name(), 0)
                               for v in variables}
                    detail = ", ".join(f"{k}={v}" for k, v in binding.items())
                    self.hits += 1
                    return Check("sat", detail, binding, index)
        self.calls += 1
        return query(formula, timeout_ms)

    def record(self, index, candidate):
        report = candidate.report
        self.rounds.append({
            "round": index, "invariant": candidate.invariant, "rank": candidate.rank,
            "verdict": report.verdict, "domain": report.domain.status,
            "failures": describe(candidate.model, report),
        })
        if self.reuse:
            for check in report.checks.values():
                if check.status == "sat" and check.assignment is not None and not check.reused_from:
                    self.samples.append((index, check.assignment))
