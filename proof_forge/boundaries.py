"""Concrete probes are bug hints only. Require native replay before reporting."""
import ast
from itertools import islice
from time import monotonic

from .counterexample import Evidence, replay
from .frontend import condition
from .interpreter import StepLimit, evaluate, run
from .symbolic import read_spec
from .ir import While


def points(trees, arity):
    anchors = {0: None}
    for tree in trees:
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and type(node.value) is int:
                anchors[node.value] = None
                if len(anchors) >= 16:
                    break
    # Include products such as block size * discount threshold.
    numbers = list(anchors)
    centers = numbers + [-x for x in numbers] + [x*y for x in numbers for y in numbers if x*y]
    seen = set()
    for center in centers:
        for x in (center, center-1, center+1):
            for i in range(-1, arity):
                args = tuple(x if j == i or i < 0 else 0 for j in range(arity))
                if args not in seen:
                    seen.add(args)
                    yield args


def probe(source, spec, fn, timeout_ms):
    deadline = monotonic() + timeout_ms / 1000
    contract = read_spec(spec, any(isinstance(s, While) for s in fn.body))["contract"]
    pre, post = (ast.parse(contract[k].strip(), mode="eval").body
                 for k in ("requires", "ensures"))
    names = ["old_" + p for p in fn.params]
    domain = condition(pre, set(names))
    goal = condition(post, {*names, "result"})
    stats = dict(tried=0, outside=0, limited=0, timed_out=False, max_iterations=256)
    for args in islice(points([ast.parse(source), pre, post], len(names)), 64):
        if monotonic() >= deadline:
            stats["timed_out"] = True
            break
        env = dict(zip(names, args))
        if not evaluate(domain, env):
            stats["outside"] += 1
            continue
        stats["tried"] += 1
        try:
            env["result"] = run(fn, *args, max_iterations=256)
        except StepLimit:
            stats["limited"] += 1
            continue
        if not evaluate(goal, env):
            evidence = replay(source, spec, args, 256)
            if evidence.status in ("MATCH", "OUTSIDE_DOMAIN"):
                evidence = Evidence("MODEL_MISMATCH", "边界输入重放不一致", args)
            return evidence, stats
    return None, stats
