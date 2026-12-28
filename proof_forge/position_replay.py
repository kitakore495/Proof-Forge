"""Concrete replay of a failed position query. No abstract states are inputs."""
from itertools import combinations, combinations_with_replacement
import json
import subprocess
import sys

import z3 as z

from .interpreter import evaluate
from .position_ir import SAVED


def concrete(scan, xs, params):
    table = {}
    for j, x in enumerate(xs):
        env = {**params, scan.index: j, scan.item: x}
        for name, expr in scan.aliases:
            env[name] = evaluate(expr, env)
        for probe in scan.probes:
            if probe.lookup is not None:
                read = evaluate(probe.lookup, env)
                if read not in table:
                    continue
                env[SAVED] = table[read]
            if probe.guard is None or evaluate(probe.guard, env):
                return ([evaluate(e, env) for e in scan.pair] if scan.pair else scan.positive), j+1
        key = evaluate(scan.key, env)
        if not scan.keep or key not in table:
            table[key] = evaluate(scan.value, env)
    return ([] if scan.pair else not scan.positive), len(xs)


def matches(scan, xs, params):
    pairs = combinations_with_replacement if scan.allow_same else combinations
    return [[i, j] for i, j in pairs(range(len(xs)), 2)
            if evaluate(scan.goal, dict(params, i=i, j=j, left=xs[i], right=xs[j]))]


# Only the exact string validated by a supported scan parser reaches this worker.
_WORKER = """
import json, sys
src, name, args = json.loads(sys.stdin.buffer.read())
scope = dict(__builtins__={}, range=range, enumerate=enumerate, int=int, bool=bool, list=list, sum=sum, len=len)
exec(compile(src, "<checked scan>", "exec"), scope)
print(json.dumps(scope[name](*args)))
"""


def native(source, name, args):
    proc = subprocess.run([sys.executable, "-I", "-S", "-c", _WORKER],
                          input=json.dumps([source, name, args]).encode("ascii"),
                          timeout=2, check=True, capture_output=True)
    return json.loads(proc.stdout)


def refute(source, model, info, limit):
    scan = model.scan
    info["search_limit"] = limit
    for n, bad in model.violations(limit):
        solver = z.Solver()
        solver.set(timeout=500)
        solver.add(bad)
        status = solver.check()
        if status == z.unknown:
            info["search_inconclusive"] = True
            continue
        if status == z.unsat:
            continue
        m = solver.model()

        def value(t):
            return m.eval(t, model_completion=True).as_long()

        xs = [value(model.xs[i]) for i in range(n)]
        params = {name: value(t) for name, t in model.params.items()}
        args = [xs, *params.values()]
        got, depth = (model.concrete(xs, params) if hasattr(model, "concrete")
                      else concrete(scan, xs, params))
        valid = matches(scan, xs, params)
        expected = bool(valid) == scan.positive
        correct = (got in valid if valid else got == []) if scan.pair else got == expected
        try:
            actual = native(source, scan.name, args)
        except (subprocess.SubprocessError, ValueError, OSError):
            info.update(status="CHECK_ERROR", reason="原程序重放失败，不能确认反例")
            return
        if correct or json.dumps(got) != json.dumps(actual):
            info.update(status="CHECK_ERROR", reason="符号模型、解释器或原程序重放结果不一致")
            return
        info.update(status="DISPROVED",
                    evidence=dict(status="REPLAYED", inputs=args, actual=actual, depth=depth,
                                  expected=None if scan.pair else expected, valid_pairs=valid))
        return
