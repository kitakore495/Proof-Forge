"""Induction over indexed scans: first hit or number of matching positions."""
import ast
import keyword
import subprocess
import tomllib

import z3

from . import affine
from .core import query
from .counterexample import _native
from .frontend import binary, block, condition, integer
from .ir import Expr
from .interpreter import evaluate
from .sequence import scan_function
from .symbolic import execute, term


FIELDS = {"index", "value", "left", "right", "total", "length"}


def reduction(node, names):
    """Total integer result expressions over counters, also used by the contract."""
    if isinstance(node, ast.IfExp):
        return Expr(node.lineno, "select", (condition(node.test, names),
                                            reduction(node.body, names),
                                            reduction(node.orelse, names)))
    if isinstance(node, ast.Call):
        if (not isinstance(node.func, ast.Name) or node.func.id not in {"min", "max"}
                or node.keywords or len(node.args) != 2):
            raise ValueError("结果表达式仅允许双参数 min 和 max 调用")
        return Expr(node.lineno, node.func.id, tuple(reduction(x, names) for x in node.args))
    if isinstance(node, ast.BinOp):
        return binary(node, reduction(node.left, names), reduction(node.right, names))
    return integer(node, names)


def parse(source, counting=False, multiple=False):
    fn, arr = scan_function(source, parameters=True)
    params = [a.arg for a in fn.args.args[1:]]
    if FIELDS.intersection(params):
        raise ValueError("外部参数名与内置规约字段冲突")
    # A final chain of guarded returns is equivalent to nested conditionals.
    # Never lower arbitrary statements or early exits from inside the scan.
    result = fn.body[-1].value
    if multiple:
        while len(fn.body) >= 3 and isinstance(fn.body[-2], ast.If):
            branch = fn.body[-2]
            if (branch.orelse or len(branch.body) != 1
                    or not isinstance(branch.body[0], ast.Return)
                    or branch.body[0].value is None):
                raise ValueError("遍历后的 if 只能包含一个整数返回值，不支持 else")
            result = ast.copy_location(ast.IfExp(branch.test, branch.body[0].value, result), branch)
            del fn.body[-2]
    if len(fn.body) < 2 or not isinstance(fn.body[-2], ast.For):
        raise ValueError("需要末尾 for 和无解返回值")
    loop = fn.body[-2]
    bound = {arr, fn.name} | {n.id for n in ast.walk(fn)
                              if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    if multiple and (bound | set(params)) & {"min", "max"}:
        raise ValueError("不能遮蔽 min 或 max")
    if bound & {"sum", "enumerate", "len"}:
        raise ValueError("不能遮蔽 sum、len 或 enumerate")

    def call(node, name):
        return (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == name and not node.keywords and len(node.args) == 1
                and isinstance(node.args[0], ast.Name) and node.args[0].id == arr)

    if (multiple and isinstance(loop.iter, ast.Name) and loop.iter.id == arr
            and isinstance(loop.target, ast.Name) and not loop.orelse):
        idx, item = "@implicit", loop.target.id
    elif (loop.orelse or not call(loop.iter, "enumerate")
            or not isinstance(loop.target, ast.Tuple) or len(loop.target.elts) != 2
            or not all(isinstance(x, ast.Name) for x in loop.target.elts)):
        raise ValueError("需要 for 下标, 元素 in enumerate(输入列表)")
    else:
        idx, item = (x.id for x in loop.target.elts)
    if idx == item:
        raise ValueError("下标与元素不能同名")
    total = z3.FreshInt("total")
    length = z3.FreshInt("length")
    base = {k: z3.FreshInt("parameter") for k in params}
    for stmt in fn.body[:-2]:
        if (not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1
                or not isinstance(stmt.targets[0], ast.Name) or stmt.targets[0].id in (idx, item)):
            raise ValueError("遍历前只允许标量初始化、len 或 sum(输入列表)")
        base[stmt.targets[0].id] = (total if call(stmt.value, "sum")
                                    else length if call(stmt.value, "len")
                                    else term(integer(stmt.value, set(base)), base))
    miss = (reduction if multiple else integer)(result, set(base))
    if counting:
        body, _ = block(loop.body, set(base) | {idx, item})

        def advance(state, i, x):
            following = execute(body, {**state, idx: i, item: x})
            return z3.BoolVal(False), z3.IntVal(0), {k: following[k] for k in base}

        return fn.name, params, total, length, base, advance, miss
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

    def visit(state, i, x):
        here = execute(before, {**state, idx: i, item: x})
        following = execute(after, here)
        return term(guard, here), term(answer, here), {k: following[k] for k in base}

    return fn.name, params, total, length, base, visit, miss


def context(i, x, left, total, length):
    return dict(index=i, value=x, left=left, total=total, right=total-left-x, length=length)


def observations(expr):
    """Expose unary count residues and comparisons used in the result."""
    if (expr.op in {"%", "==", "!=", "<", "<=", ">", ">="}
            and expr.args[0].op == "var" and expr.args[1].op == "int"):
        yield expr
    for arg in expr.args:
        yield from observations(arg)


def prove(total, length, base, visit, miss, predicates, output, info):
    state = {k: z3.FreshInt("var") for k in base}
    i, x, left = (z3.FreshInt(k) for k in ("index", "item", "left"))
    stop, answer, after = visit(state, i, x)
    frozen = {k: state[k] for k in info["parameters"]}
    env = {**frozen, **context(i, x, left, total, length)}
    matches = {k: term(p, env) for k, p in predicates.items()}
    zero = z3.IntVal(0)
    counting = info["count_match"]
    hits = {}
    current = (*state.values(), total, length, i, left)
    entry = (*base.values(), total, length, zero, zero)
    following = (*after.values(), total, length, i+1, left+x)
    names = [*state, "@total", "@length", "@index", "@left"]
    hit_start = len(current)
    if counting:
        for key, match in matches.items():
            hits[key] = z3.FreshInt("hits")
            current += (hits[key],)
            entry += (zero,)
            following += (hits[key] + z3.If(match, 1, 0),)
            names.append("@" + key)
    else:
        match = matches["hits"]
    def bounds(values):
        return z3.And(*[values[j] >= 0 for j in range(hit_start, hit_start + len(hits))])

    if info.get("counts"):
        # Every feature is a pure function recomputed on all three tuples.
        # No free symbols or assumed recurrences for derived observations.
        def lift(expr, values):
            env = dict(zip(hits, values[hit_start:hit_start + len(hits)], strict=True))
            value = term(expr, env)
            return z3.If(value, 1, 0) if z3.is_bool(value) else value

        for expr in dict.fromkeys(observations(output)):
            if len(current) >= 32:
                break
            current += (lift(expr, current),)
            entry += (lift(expr, entry),)
            following += (lift(expr, following),)
            names.append("@" + str(expr))
            key, constant = (a.value for a in expr.args)
            words = {"==": "等于", "!=": "不等于", "<": "小于", "<=": "不超过",
                     ">": "大于", ">=": "至少为"}
            detail = (f"计数 {key} 除以 {constant} 的余数" if expr.op == "%"
                      else f"计数 {key} {words[expr.op]} {constant} 时取 1，否则取 0")
            info.setdefault("observations", {})[names[-1]] = detail
    domain = length >= info["min_length"]
    active = z3.And(domain, i >= 0, i < length)

    def check(expr):
        solver = z3.Solver()
        solver.set(timeout=400)
        solver.add(expr)
        status = solver.check()
        if status == z3.unknown:
            raise TimeoutError(solver.reason_unknown())
        return solver.model() if status == z3.sat else None

    try:
        rows = affine.infer_rows(current, domain, entry, z3.And(active, bounds(current), z3.Not(stop)),
                                 following, check)
    except TimeoutError as exc:
        info["checks"]["infer"] = str(exc)
        return False
    labels = [z3.Int(k) for k in names]
    info["relations"] = [affine.render(row, labels) for row in rows]

    def invariant(values):
        return z3.And(bounds(values), *affine.equations(rows, values))

    # At entry no index precedes 0. A continuing step extends the excluded
    # prefix by exactly the current non-match. At exhaustion left == total.
    inv = z3.And(active, invariant(current))
    end = z3.And(domain, i == length, left == total, invariant(current))
    obligations = [
        ("init", z3.And(domain, z3.Not(invariant(entry)))),
        ("preserve", z3.And(inv, z3.Not(stop), z3.Not(invariant(following)))),
        ("exhausted", z3.And(end, term(miss, state) != (term(output, hits) if counting else -1))),
    ]
    if not counting:
        obligations[1:1] = [
            ("skip", z3.And(inv, z3.Not(stop), match)),
            ("hit", z3.And(inv, stop, z3.Or(z3.Not(match), answer != i))),
        ]
    for name, bad in obligations:
        result = query(bad, 700)
        info["checks"][name] = result.status
        if result.status != "unsat":
            info["failed"] = name
            return False
    return True


def replay(source, total, length, base, visit, miss, predicates, output, info):
    counting = info["count_match"]
    frozen = {k: base[k] for k in info["parameters"]}
    for n in range(info["min_length"], info["search_limit"]+1):
        xs = [z3.FreshInt("input") for _ in range(n)]
        state = base
        steps = []
        left = z3.IntVal(0)
        for j, x in enumerate(xs):
            i = z3.IntVal(j)
            stop, answer, state = visit(state, i, x)
            env = {**frozen, **context(i, x, left, total, length)}
            steps.append((stop, answer, {k: term(p, env) for k, p in predicates.items()}))
            left = left + x
        result, target, depth = term(miss, state), z3.IntVal(0 if counting else -1), z3.IntVal(n)
        counts = {k: z3.IntVal(0) for k in predicates}
        for j in reversed(range(n)):
            stop, answer, match = steps[j]
            result = z3.If(stop, answer, result)
            if counting:
                for k in predicates:
                    counts[k] += z3.If(match[k], 1, 0)
            else:
                target = z3.If(match["hits"], j, target)
            depth = z3.If(stop, j+1, depth)
        if counting:
            target = term(output, counts)
        bad = query(z3.And(length == n, total == left, result != target), 600)
        if bad.status != "sat":
            if bad.status != "unsat":
                info["search_inconclusive"] = True
            continue
        values = [bad.assignment.get(str(x), 0) for x in xs]
        pairs = [(x, z3.IntVal(v)) for x, v in zip(xs, values)]
        params = {k: bad.assignment.get(str(x), 0) for k, x in frozen.items()}
        pairs.extend((x, z3.IntVal(params[k])) for k, x in frozen.items())
        pairs.extend([(total, z3.IntVal(sum(values))), (length, z3.IntVal(n))])

        def number(expr):
            return z3.simplify(z3.substitute(expr, *pairs)).as_long()

        try:
            inputs = [values, *params.values()]
            actual = _native(source, info["function"], inputs)
            matches = {k: [j for j, x in enumerate(values) if evaluate(p, dict(
                index=j, value=x, length=n, left=sum(values[:j]), right=sum(values[j+1:]),
                total=sum(values), **params))] for k, p in predicates.items()}
            expected = (evaluate(output, {k: len(m) for k, m in matches.items()})
                        if counting else next(iter(matches["hits"]), -1))
            if actual == expected or actual != number(result) or expected != number(target):
                raise ValueError
            info.update(status="DISPROVED", evidence=dict(status="VIOLATION", inputs=inputs,
                        actual=actual, expected=expected, depth=number(depth), length=n))
        except (ValueError, OSError, subprocess.SubprocessError, z3.Z3Exception):
            info.update(status="CHECK_ERROR", reason="下标扫描重放失败或结果不一致")
        return


def analyze(source, spec, bound):
    data = tomllib.loads(spec)
    multiple = "counts" in data
    counting = multiple or "count_match" in data
    kind = "counts" if multiple else ("count_match" if counting else "first_match")
    goal = data.get(kind)
    required = {"when", "result"} if multiple else {"when"}
    if (set(data) != {kind} or not isinstance(goal, dict)
            or set(goal) - {"min_length"} != required):
        raise ValueError("规约字段不完整或有未知字段")
    minimum = goal.get("min_length", 0)
    if type(minimum) is not int or minimum < 0:
        raise ValueError("min_length 必须是非负整数")
    name, params, *args = parse(source, counting, multiple)
    clauses = goal["when"] if multiple else {"hits": goal["when"]}
    result = goal.get("result", "hits")
    if (not isinstance(clauses, dict) or not clauses or not isinstance(result, str)
            or any(not k.isidentifier() or not k.isascii() or keyword.iskeyword(k)
                   or k in {"max", "min"} or not isinstance(v, str) for k, v in clauses.items())):
        raise ValueError("需要非空的命名条件表和整数结果表达式")
    predicates = {k: condition(ast.parse(v, mode="eval").body, FIELDS.union(params))
                  for k, v in clauses.items()}
    output = reduction(ast.parse(result, mode="eval").body, set(clauses))
    target = "下标个数" if counting else "最小下标，无解返回 -1"
    summary = (f"分别计数 {clauses}，返回 {result}" if multiple
               else f"返回满足 {goal['when']} 的{target}")
    info = dict(function=name, first_match=not counting, count_match=counting, min_length=minimum,
                api_calls=0, termination=True, checks={}, parameters=params,
                contract={"ensures": f"长度至少为 {minimum}，{summary}"},
                status="UNKNOWN", bound=bound)
    if multiple:
        info["counts"] = list(clauses)
    if prove(*args, predicates, output, info):
        info.update(status="PROVED", proof=spec)
    else:
        info["search_limit"] = min(bound, 8)
        replay(source, *args, predicates, output, info)
    return info
