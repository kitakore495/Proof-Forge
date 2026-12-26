"""Prove first-hit search by induction on prefixes with no earlier match."""
import ast
import subprocess
import tomllib

import z3

from . import affine
from .core import query
from .counterexample import _native
from .frontend import block, condition, integer
from .interpreter import evaluate
from .sequence import scan_function
from .symbolic import execute, term


def parse(source):
    fn, arr = scan_function(source)
    if len(fn.body) < 2 or not isinstance(fn.body[-2], ast.For):
        raise ValueError("需要末尾 for 和无解返回值")
    loop = fn.body[-2]
    bound = {arr, fn.name} | {n.id for n in ast.walk(fn)
                              if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    if bound & {"sum", "enumerate"}:
        raise ValueError("不能遮蔽 sum 或 enumerate")

    def call(node, name):
        return (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == name and not node.keywords and len(node.args) == 1
                and isinstance(node.args[0], ast.Name) and node.args[0].id == arr)

    if (loop.orelse or not call(loop.iter, "enumerate")
            or not isinstance(loop.target, ast.Tuple) or len(loop.target.elts) != 2
            or not all(isinstance(x, ast.Name) for x in loop.target.elts)):
        raise ValueError("需要 for 下标, 元素 in enumerate(输入列表)")
    idx, item = (x.id for x in loop.target.elts)
    if idx == item:
        raise ValueError("下标与元素不能同名")
    total = z3.FreshInt("total")
    base = {}
    for stmt in fn.body[:-2]:
        if (not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1
                or not isinstance(stmt.targets[0], ast.Name) or stmt.targets[0].id in (idx, item)):
            raise ValueError("遍历前只允许标量初始化或 sum(输入列表)")
        base[stmt.targets[0].id] = (total if call(stmt.value, "sum")
                                    else term(integer(stmt.value, set(base)), base))
    branches = [j for j, s in enumerate(loop.body) if isinstance(s, ast.If)
                and not s.orelse and len(s.body) == 1 and isinstance(s.body[0], ast.Return)]
    if len(branches) != 1:
        raise ValueError("需要一个 if 命中后直接返回下标")
    j, = branches
    branch = loop.body[j]
    before, names = block(loop.body[:j], set(base) | {idx, item})
    guard = condition(branch.test, names)
    answer = integer(branch.body[0].value, names)
    after, _ = block(loop.body[j+1:], names)
    miss = integer(fn.body[-1].value, set(base))

    def visit(state, i, x):
        here = execute(before, {**state, idx: i, item: x})
        following = execute(after, here)
        return term(guard, here), term(answer, here), {k: following[k] for k in base}

    return fn.name, total, base, visit, miss


def context(i, x, left, total):
    return dict(index=i, value=x, left=left, total=total, right=total-left-x)


def prove(total, base, visit, miss, predicate, info):
    state = {k: z3.FreshInt("var") for k in base}
    i, x, left = (z3.FreshInt(k) for k in ("index", "item", "left"))
    stop, answer, after = visit(state, i, x)
    match = term(predicate, context(i, x, left, total))
    zero = z3.IntVal(0)
    current = (*state.values(), total, i, left)
    entry = (*base.values(), total, zero, zero)
    following = (*after.values(), total, i+1, left+x)

    def check(expr):
        solver = z3.Solver()
        solver.set(timeout=400)
        solver.add(expr)
        status = solver.check()
        if status == z3.unknown:
            raise TimeoutError(solver.reason_unknown())
        return solver.model() if status == z3.sat else None

    try:
        rows = affine.infer_rows(current, z3.BoolVal(True), entry, z3.Not(stop), following, check)
    except TimeoutError as exc:
        info["checks"]["infer"] = str(exc)
        return False
    labels = [z3.Int(k) for k in (*state, "@total", "@index", "@left")]
    info["relations"] = [affine.render(row, labels) for row in rows]

    def invariant(values):
        return z3.And(values[-2] >= 0, *affine.equations(rows, values))

    # At entry no index precedes 0. A continuing step extends the excluded
    # prefix by exactly the current non-match. At exhaustion left == total.
    inv = invariant(current)
    for name, bad in [
        ("init", z3.Not(invariant(entry))),
        ("skip", z3.And(inv, z3.Not(stop), match)),
        ("preserve", z3.And(inv, z3.Not(stop), z3.Not(invariant(following)))),
        ("hit", z3.And(inv, stop, z3.Or(z3.Not(match), answer != i))),
        ("exhausted", z3.And(inv, left == total, term(miss, state) != -1)),
    ]:
        result = query(bad, 700)
        info["checks"][name] = result.status
        if result.status != "unsat":
            info["failed"] = name
            return False
    return True


def replay(source, total, base, visit, miss, predicate, info):
    for n in range(info["search_limit"]+1):
        xs = [z3.FreshInt("input") for _ in range(n)]
        state = base
        steps = []
        left = z3.IntVal(0)
        for j, x in enumerate(xs):
            i = z3.IntVal(j)
            stop, answer, state = visit(state, i, x)
            steps.append((stop, answer, term(predicate, context(i, x, left, total))))
            left = left + x
        result, target, depth = term(miss, state), z3.IntVal(-1), z3.IntVal(n)
        for j in reversed(range(n)):
            stop, answer, match = steps[j]
            result = z3.If(stop, answer, result)
            target = z3.If(match, j, target)
            depth = z3.If(stop, j+1, depth)
        bad = query(z3.And(total == left, result != target), 600)
        if bad.status != "sat":
            if bad.status != "unsat":
                info["search_inconclusive"] = True
            continue
        values = [bad.assignment.get(str(x), 0) for x in xs]
        pairs = [(x, z3.IntVal(v)) for x, v in zip(xs, values)] + [(total, z3.IntVal(sum(values)))]

        def number(expr):
            return z3.simplify(z3.substitute(expr, *pairs)).as_long()

        try:
            actual = _native(source, info["function"], (values,))
            expected = next((j for j, x in enumerate(values) if evaluate(predicate, dict(
                index=j, value=x, left=sum(values[:j]), right=sum(values[j+1:]), total=sum(values)))), -1)
            if actual == expected or actual != number(result) or expected != number(target):
                raise ValueError
            info.update(status="DISPROVED", evidence=dict(status="VIOLATION", inputs=[values],
                        actual=actual, expected=expected, depth=number(depth), length=n))
        except (ValueError, OSError, subprocess.SubprocessError, z3.Z3Exception):
            info.update(status="CHECK_ERROR", reason="首次命中重放失败或结果不一致")
        return


def analyze(source, spec, bound):
    data = tomllib.loads(spec)
    goal = data.get("first_match")
    if (set(data) != {"first_match"} or not isinstance(goal, dict) or set(goal) != {"when"}
            or not isinstance(goal["when"], str)):
        raise ValueError("请在 [first_match] 下仅提供 when 条件字符串")
    predicate = condition(ast.parse(goal["when"], mode="eval").body,
                          {"index", "value", "left", "right", "total"})
    name, *args = parse(source)
    info = dict(function=name, first_match=True, api_calls=0, termination=True, checks={},
                contract={"ensures": f"返回满足 {goal['when']} 的最小下标，无解返回 -1"},
                status="UNKNOWN", bound=bound)
    if prove(*args, predicate, info):
        info.update(status="PROVED", proof=spec)
    else:
        info["search_limit"] = min(bound, 8)
        replay(source, *args, predicate, info)
    return info
