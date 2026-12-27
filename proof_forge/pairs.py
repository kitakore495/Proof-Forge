"""Prefix induction for counting ordered pairs via an integer frequency map.

The contract counts i < j in the indicated stream.  At each cut the program
map and the mathematical histogram share an arbitrary Int -> Int array.
No finite domain, injectivity or bounds on the keys are assumed.
"""
import ast
from copy import deepcopy
from itertools import permutations
import subprocess
import tomllib

import z3

from .counterexample import _native
from .frontend import integer
from .sequence import loop_item, scan_function
from .symbolic import term


def contract(spec):
    data = tomllib.loads(spec)
    cfg = data.get("pairs")
    if set(data) != {"pairs"} or not isinstance(cfg, dict) or set(cfg) != {"stream", "match"}:
        raise ValueError("pairs 需要 stream 和 match")
    stream, match = cfg["stream"], cfg["match"]
    if stream not in ("value", "prefix_sum") or match not in ("difference", "sum", "equal"):
        raise ValueError("未知配对目标")
    return stream, match


def expected(values, stream, match, k):
    # Definition by indices, independent of the hash-table recurrence.
    xs = ([sum(values[:j]) for j in range(len(values)+1)]
          if stream == "prefix_sum" else values)
    return sum((b-a == k if match == "difference" else
                a+b == k if match == "sum" else a == b)
               for j, b in enumerate(xs) for a in xs[:j])


def empty():
    return z3.K(z3.IntSort(), z3.IntVal(0))


def parse(source, match):
    fn, arr = scan_function(source, parameters=True)
    args = [a.arg for a in fn.args.args]
    if len(args) != (1 if match == "equal" else 2):
        raise ValueError("相等配对只需列表，其余目标另需一个整数参数")
    if len(fn.body) < 4 or not isinstance(fn.body[-2], ast.For):
        raise ValueError("需要初始化、一次顺序扫描和返回值")
    loop = fn.body[-2]
    item = loop_item(loop, arr)
    initial, table = {}, None
    for stmt in fn.body[:-2]:
        if (not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1
                or not isinstance(stmt.targets[0], ast.Name)):
            raise ValueError("配对扫描需要分别初始化")
        name = stmt.targets[0].id
        if name in initial or name in (table, item):
            raise ValueError("初始化名称重复")
        if isinstance(stmt.value, ast.Dict):
            if table is not None:
                raise ValueError("只允许一个整数频次字典")
            table, seed = name, empty()
            for key, val in zip(stmt.value.keys, stmt.value.values):
                if key is None:
                    raise ValueError("不支持字典展开")
                seed = z3.Store(seed, term(integer(key, set()), {}), term(integer(val, set()), {}))
        else:
            initial[name] = term(integer(stmt.value, set()), {})
    if table is None or not 1 <= len(initial) <= 6:
        raise ValueError("需要一个频次字典及 1 到 6 个整数状态")
    output = integer(fn.body[-1].value, set(initial))
    reserved = {n.id for n in ast.walk(fn) if isinstance(n, ast.Name)} | set(args)

    def step(state, hist, x, k):
        env = {**state, item: x}
        if len(args) == 2:
            env[args[1]] = k

        def expression(node):
            # Validate the entire arithmetic tree. Get calls are pure and
            # look up the current map, including writes earlier this round.
            scope = env.copy()

            class Reads(ast.NodeTransformer):
                def visit_Call(self, call):
                    attr = call.func
                    if (not isinstance(attr, ast.Attribute) or attr.attr != "get"
                            or not isinstance(attr.value, ast.Name) or attr.value.id != table
                            or call.keywords or len(call.args) != 2
                            or not isinstance(call.args[1], ast.Constant)
                            or type(call.args[1].value) is not int or call.args[1].value != 0):
                        raise ValueError("只支持频次字典 get(整数键, 0)")
                    index = term(integer(call.args[0], set(env)), env)
                    temp = "_read"
                    while temp in reserved or temp in scope:
                        temp += "_"
                    scope[temp] = z3.Select(hist, index)
                    return ast.copy_location(ast.Name(temp, ast.Load()), call)

            lowered = Reads().visit(deepcopy(node))
            return term(integer(lowered, set(scope)), scope)

        for stmt in loop.body:
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
                target, value = stmt.targets[0], expression(stmt.value)
                if (isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name)
                        and target.value.id == table):
                    hist = z3.Store(hist, expression(target.slice), value)
                    continue
            elif isinstance(stmt, ast.AugAssign) and isinstance(stmt.op, (ast.Add, ast.Sub)):
                target = stmt.target
                if not isinstance(target, ast.Name) or target.id not in env:
                    raise ValueError("只支持已定义整数变量增减")
                delta = expression(stmt.value)
                value = env[target.id] + (delta if isinstance(stmt.op, ast.Add) else -delta)
            else:
                raise ValueError("配对扫描体仅支持顺序赋值")
            if not isinstance(target, ast.Name) or target.id in (table, item, *args):
                raise ValueError("不能覆盖字典、参数或当前元素")
            env[target.id] = value
        return {name: env[name] for name in initial}, hist

    return fn.name, args, table, initial, seed, step, output


def solve(formula):
    solver = z3.Solver()
    solver.set(timeout=800)
    solver.add(formula)
    status = solver.check()
    return str(status), solver.model() if status == z3.sat else None


def analyze(source, spec, bound):
    stream, match = contract(spec)
    name, args, table, base, seed, step, output = parse(source, match)
    prefix = stream == "prefix_sum"
    first = z3.Store(empty(), 0, 1) if prefix else empty()
    k, x, total, count = [z3.FreshInt() for _ in range(4)]
    hist = z3.FreshConst(z3.ArraySort(z3.IntSort(), z3.IntSort()))
    desc = ("含初始零的前缀和" if prefix else "原列表") + "中 i < j 且" + {
        "difference": "后项减前项等于参数", "sum": "两项和等于参数",
        "equal": "两项相等"}[match] + "的配对数"
    data = dict(function=name, parameters=args, pairs=True, contract={"ensures": desc},
                status="UNKNOWN", bound=bound, termination=True, api_calls=0, steps=[])

    def advance(h, old, c, item):
        key = old + item if prefix else item
        lookup = key-k if match == "difference" else k-key if match == "sum" else key
        return z3.Store(h, key, h[key]+1), key, c + h[lookup]

    arbitrary = {v: z3.FreshInt() for v in base}
    step(arbitrary, hist, x, k)  # validate even if no mapping exists
    next_hist, key, answer = advance(hist, total, count, x)
    for order in permutations(base, 2 if prefix else 1):
        env = {**arbitrary, order[0]: count}
        if prefix:
            env[order[1]] = total
        after, updated = step(env, hist, x, k)
        obligations = dict(init=z3.Or(seed != first, *(base[v] != 0 for v in order)),
                           histogram=updated != next_hist, count=after[order[0]] != answer,
                           output=term(output, env) != count)
        if prefix:
            obligations["prefix"] = after[order[1]] != key
        checks = {}
        for label, violation in obligations.items():
            checks[label], _ = solve(violation)
            if checks[label] != "unsat":
                break
        data["steps"].append(dict(method="pairs", mapping=order, checks=checks,
                                  status=checks[label]))
        if all(s == "unsat" for s in checks.values()):
            return dict(data, status="PROVED", proof=spec, table=table, mapping=order)

    # Search only concrete finite prefixes, with independent native replay.
    limit = min(bound, 8)
    env, h, ref, prev, c = base, seed, first, z3.IntVal(0), z3.IntVal(0)
    items = []
    for n in range(limit+1):
        out = term(output, env)
        status, model = solve(out != c)
        if status == "sat":
            def number(expr):
                return model.eval(expr, model_completion=True).as_long()
            values, target = list(map(number, items)), number(k)
            inputs = [values, target] if len(args) == 2 else [values]
            goal = expected(values, stream, match, target)
            try:
                actual = _native(source, name, inputs)
            except (ValueError, OSError, subprocess.SubprocessError):
                return dict(data, status="CHECK_ERROR", reason="原函数重放失败")
            if actual != number(out) or goal != number(c) or actual == goal:
                return dict(data, status="CHECK_ERROR", reason="原函数、模型或独立配对计数不一致")
            return dict(data, status="DISPROVED", evidence=dict(
                status="VIOLATION", inputs=inputs, expected=goal, actual=actual, depth=n))
        if status == "unknown":
            data["search_inconclusive"] = True
        if n < limit:
            item = z3.FreshInt()
            items.append(item)
            env, h = step(env, h, item, k)
            ref, prev, c = advance(ref, prev, c, item)
    return dict(data, search_limit=limit)
