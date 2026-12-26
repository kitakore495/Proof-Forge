"""Search exact exit depths. A solver model alone never establishes a bug."""
import ast
import json
import subprocess
import sys
from dataclasses import dataclass
from time import monotonic

import z3

from .core import Direct
from .frontend import condition, parse
from .interpreter import StepLimit, evaluate, run
from .ir import While
from .symbolic import read_spec


@dataclass(frozen=True)
class Evidence:
    status: str
    detail: str = ""
    inputs: tuple[int, ...] = ()
    depth: int | None = None
    actual: int | None = None
    expected: int | None = None
    states: tuple[dict, ...] = ()


def find(model, params, bound, timeout_ms):
    """One incremental solver, a shared time budget, no invariant assumptions."""
    deadline = monotonic() + timeout_ms / 1000
    solver = z3.Tactic("qflia").solver()
    solver.add(model.pre)
    direct = isinstance(model, Direct)
    current = () if direct else model.init
    limit = 0 if direct else bound
    for depth in range(limit + 1):
        if direct:
            violation = z3.Not(model.post)
        else:
            pairs = tuple(zip(model.state, current, strict=True))
            guard = z3.substitute(model.guard, *pairs)
            post = z3.substitute(model.post, *pairs)
            violation = z3.And(z3.Not(guard), z3.Not(post))

        left = int((deadline - monotonic()) * 1000)
        if left <= 0:
            return Evidence("SEARCH_TIMEOUT", depth=depth)
        solver.set(timeout=left)
        solver.push()
        solver.add(violation)
        answer = solver.check()
        if answer == z3.sat:
            witness = solver.model()
            args = tuple(witness.eval(z3.Int("old_" + p), model_completion=True).as_long()
                         for p in params)
            return Evidence("CANDIDATE", inputs=args, depth=depth)
        if answer == z3.unknown:
            reason = solver.reason_unknown()
            code = "SEARCH_TIMEOUT" if "timeout" in reason.lower() else "SEARCH_UNKNOWN"
            return Evidence(code, reason, depth=depth)
        solver.pop()
        if depth < limit:
            # Keep every earlier guard true. Fresh state symbols avoid expanding
            # branch expressions into exponentially large trees.
            solver.add(guard)
            nxt = tuple(z3.FreshInt("step") for _ in current)
            for symbol, rhs in zip(nxt, model.step, strict=True):
                solver.add(symbol == z3.substitute(rhs, *pairs))
            current = nxt
    return Evidence("NO_WITNESS", depth=limit)


# Only used for a freshly validated source string, never a second file read.
# Isolated Python + wall clock limit are not a general-purpose sandbox.
_WORKER = """
import json, sys
source, name, args = json.loads(sys.stdin.buffer.read())
scope = {"__builtins__": {}, "int": int, "list": list, "min": min, "max": max, "len": len}
scope.update(sum=sum, enumerate=enumerate)
exec(compile(source, "<validated>", "exec"), scope)
print(scope[name](*args))
"""


def _native(source, name, inputs):
    result = subprocess.run(
        [sys.executable, "-I", "-S", "-c", _WORKER],
        input=json.dumps([source, name, inputs]).encode("ascii"),
        capture_output=True, timeout=2, check=True,
    )
    return int(result.stdout)


def replay(source, spec, inputs, bound, *, depth=None):
    """Recheck the contract concretely, then compare the IR with CPython."""
    fn = parse(source)
    contract = read_spec(spec, any(isinstance(s, While) for s in fn.body))["contract"]
    if len(inputs) != len(fn.params) or any(type(x) is not int for x in inputs):
        raise ValueError(f"重放需要 {len(fn.params)} 个整数参数")
    env = {"old_" + p: v for p, v in zip(fn.params, inputs)}

    def predicate(key):
        return condition(ast.parse(contract[key].strip(), mode="eval").body, set(env))

    if not evaluate(predicate("requires"), env):
        return Evidence("OUTSIDE_DOMAIN", inputs=inputs)
    states = []

    def trace(line, iteration, state):
        states.append(state)

    try:
        simulated = run(fn, *inputs, max_iterations=bound, trace=trace)
        actual_depth = max(0, len(states) - 1)
        if depth is not None and depth != actual_depth:
            return Evidence("MODEL_MISMATCH", "循环轮数不一致", inputs, depth)
        actual = _native(source, fn.name, inputs)
    except StepLimit as exc:
        return Evidence("REPLAY_LIMIT", str(exc), inputs)
    except subprocess.TimeoutExpired:
        return Evidence("REPLAY_TIMEOUT", "Python 重放超过 2 秒", inputs)
    except (OSError, subprocess.CalledProcessError, ValueError) as exc:
        return Evidence("REPLAY_ERROR", type(exc).__name__, inputs)
    if simulated != actual:
        return Evidence("MODEL_MISMATCH", "IR 与原程序返回值不同", inputs, actual_depth)
    env["result"] = actual
    goal = predicate("ensures")
    expected = None
    def uses_result(expr):
        return expr.value == "result" or any(uses_result(arg) for arg in expr.args)

    if goal.op == "==" and goal.args[0].value == "result" and not uses_result(goal.args[1]):
        expected = evaluate(goal.args[1], env)
    status = "MATCH" if evaluate(goal, env) else "VIOLATION"
    return Evidence(status, contract["ensures"], inputs, actual_depth, actual,
                    expected, tuple(states))


def diagnose(source, spec, fn, model, report, *, bound=8, timeout_ms=5000, inputs=None):
    if bound < 0 or timeout_ms <= 0:
        raise ValueError("检查预算无效")
    if report.domain.status != "sat":
        return None
    if inputs is not None:
        evidence = replay(source, spec, inputs, bound)
    elif report.partial:
        return None  # A bad rank alone cannot refute functional correctness.
    else:
        candidate = find(model, fn.params, bound, timeout_ms)
        if candidate.status != "CANDIDATE":
            return candidate
        evidence = replay(source, spec, candidate.inputs, bound, depth=candidate.depth)
        if evidence.status in ("MATCH", "OUTSIDE_DOMAIN"):
            return Evidence("MODEL_MISMATCH", "候选未通过具体规约复核", candidate.inputs)
    if report.partial and evidence.status == "VIOLATION":
        return Evidence("MODEL_MISMATCH", "已证结论与重放冲突", evidence.inputs)
    return evidence
