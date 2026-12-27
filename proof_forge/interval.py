"""Verify partition searches on nondecreasing integer lists.

For a frozen target, L and U count values strictly below and at most the
target. In bounds, comparing A[i] to the target is exactly comparing the
region of i to the middle region [L,U). No assumption about invalid reads.
"""
import ast
from dataclasses import dataclass
from itertools import permutations
import subprocess
import tomllib

import z3

from .core import query
from .counterexample import _native
from .frontend import CMP, block, condition, integer
from .sequence import scan_function
from .symbolic import SYMBOLIC, execute, term


DESCRIPTIONS = {
    "lower": "首个大于等于目标的位置，不存在则为列表长度",
    "upper": "首个严格大于目标的位置，不存在则为列表长度",
    "first_equal": "首个等于目标的位置，不存在则为 -1",
}


@dataclass
class Search:
    name: str
    endpoints: tuple
    inputs: tuple
    state: tuple
    start: tuple
    guard: object
    next: tuple
    body_safe: object
    exit_safe: object
    result: object


def parse(source):
    fn, arr = scan_function(source, parameters=True)
    if len(fn.args.args) != 2:
        raise ValueError("区间搜索需要一个列表和一个只读整数参数")
    target = fn.args.args[1].arg
    names = {arr, target, fn.name} | {n.id for n in ast.walk(fn) if isinstance(n, ast.Name)}
    if "len" in {arr, target, fn.name} or any(
            isinstance(n, ast.Name) and n.id == "len" and isinstance(n.ctx, ast.Store)
            for n in ast.walk(fn)):
        raise ValueError("不能遮蔽 len")
    size = "_pf_length"
    while size in names:
        size += "_"

    class Length(ast.NodeTransformer):
        def visit_Call(self, node):
            if (isinstance(node.func, ast.Name) and node.func.id == "len" and not node.keywords
                    and len(node.args) == 1 and isinstance(node.args[0], ast.Name)
                    and node.args[0].id == arr):
                return ast.copy_location(ast.Name(id=size, ctx=ast.Load()), node)
            raise ValueError("区间搜索只允许调用 len(输入列表)")

    Length().visit(fn)
    if len(fn.body) not in (4, 5) or not isinstance(fn.body[2], ast.While):
        raise ValueError("需要初始化两个端点、一个 while 和末尾返回")
    loop = fn.body[2]
    if loop.orelse or not isinstance(loop.body[-1], ast.If):
        raise ValueError("循环末尾需要根据比较更新端点，不支持 while else")
    n, lower, upper = z3.Ints("N L U")
    env = {size: n}
    for stmt in fn.body[:2]:
        if (not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1
                or not isinstance(stmt.targets[0], ast.Name) or stmt.targets[0].id in env):
            raise ValueError("请分别初始化两个不同的区间端点")
        env[stmt.targets[0].id] = term(integer(stmt.value, set(env)), env)
    ends = tuple(k for k in env if k != size)
    current = tuple(z3.FreshInt("end") for _ in ends)
    head = {size: n, **dict(zip(ends, current))}
    guard = term(condition(loop.test, set(head)), head)

    def test(node, scope, path, safe):
        # Short circuiting matters for e.g. p < len(a) and a[p] == x.
        if isinstance(node, ast.BoolOp):
            conjunction = isinstance(node.op, ast.And)
            result = z3.BoolVal(conjunction)
            for child in node.values:
                reach = z3.And(path, result if conjunction else z3.Not(result))
                part = test(child, scope, reach, safe)
                result = z3.And(result, part) if conjunction else z3.Or(result, part)
            return result
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return z3.Not(test(node.operand, scope, path, safe))
        if (isinstance(node, ast.Compare) and len(node.ops) == 1
                and type(node.ops[0]) in CMP):
            a, b = node.left, node.comparators[0]
            reverse = isinstance(b, ast.Subscript)
            read, other = (b, a) if reverse else (a, b)
            if isinstance(read, ast.Subscript):
                if not (isinstance(read.value, ast.Name) and read.value.id == arr
                        and isinstance(other, ast.Name) and other.id == target):
                    raise ValueError("列表元素只能与只读目标参数比较")
                i = term(integer(read.slice, set(scope)), scope)
                safe.append(z3.Implies(path, z3.And(i >= 0, i < n)))
                region = z3.If(i < lower, -1, z3.If(i < upper, 0, 1))
                op = SYMBOLIC[CMP[type(node.ops[0])]]
                return op(0, region) if reverse else op(region, 0)
        return term(condition(node, set(scope)), scope)

    prefix, defined = block(loop.body[:-1], set(head))
    here = execute(prefix, head)
    branch = loop.body[-1]
    safe = []
    take = test(branch.test, here, True, safe)
    yes = execute(block(branch.body, defined)[0], here)
    no = execute(block(branch.orelse, defined)[0], here)
    following = tuple(z3.If(take, yes[k], no[k]) for k in ends)
    result = term(integer(fn.body[-1].value, set(head)), head)
    tail_safe = []
    if len(fn.body) == 5:
        tail = fn.body[3]
        if (not isinstance(tail, ast.If) or tail.orelse or len(tail.body) != 1
                or not isinstance(tail.body[0], ast.Return)):
            raise ValueError("退出后仅支持可选的 if 条件返回与最终返回")
        hit = test(tail.test, head, True, tail_safe)
        answer = term(integer(tail.body[0].value, set(head)), head)
        result = z3.If(hit, answer, result)
    return Search(fn.name, ends, (n, lower, upper), current, tuple(env[k] for k in ends),
                  guard, following, z3.And(*safe), z3.And(*tail_safe), result)


def certify(s, kind, info):
    n, lower, upper = s.inputs
    domain = z3.And(0 <= lower, lower <= upper, upper <= n)
    cut = upper if kind == "upper" else lower
    answer = z3.If(lower < upper, lower, -1) if kind == "first_equal" else cut
    for i, j in permutations(range(2)):
        for shift in (0, 1):
            def inv(values):
                return z3.And(0 <= values[i], values[i] <= cut, cut <= values[j]+shift,
                              values[j]+shift <= n)

            head = z3.And(domain, inv(s.state))
            active, end = z3.And(head, s.guard), z3.And(head, z3.Not(s.guard))
            width = s.state[j]+shift-s.state[i]
            trial = dict(left=s.endpoints[i], right=s.endpoints[j], shift=shift, checks={})
            info["attempts"].append(trial)
            for name, bad in [
                ("init", z3.And(domain, z3.Not(inv(s.start)))),
                ("body_index", z3.And(active, z3.Not(s.body_safe))),
                ("preserve", z3.And(active, z3.Not(inv(s.next)))),
                ("positive", z3.And(active, width <= 0)),
                ("decrease", z3.And(active, s.next[j]+shift-s.next[i] >= width)),
                ("exit_index", z3.And(end, z3.Not(s.exit_safe))),
                ("return", z3.And(end, s.result != answer)),
            ]:
                outcome = query(bad, 600)
                trial["checks"][name] = outcome.status
                if outcome.status != "unsat":
                    trial["failed"] = name
                    trial["model"] = outcome.assignment
                    break
            else:
                info.update(status="PROVED", termination=True, interval_proof=trial)
                return


def search_errors(source, s, kind, info):
    # A canonical list over {-1,0,1} realizes each permitted pair of cuts.
    # No other integer observations of its elements are accepted by parse().
    for n in range(info["search_limit"]+1):
        for lower in range(n+1):
            for upper in range(lower, n+1):
                xs = [-1]*lower + [0]*(upper-lower) + [1]*(n-upper)
                args = list(zip(s.inputs, map(z3.IntVal, (n, lower, upper))))
                state = tuple(z3.simplify(z3.substitute(e, *args)) for e in s.start)
                seen = set()
                for depth in range(2*n+5):
                    def at(expr):
                        return z3.simplify(z3.substitute(expr, *args, *zip(s.state, state)))

                    key = tuple(x.as_long() for x in state)
                    if key in seen:
                        info["repeated_state"] = True
                        break
                    seen.add(key)
                    active = z3.is_true(at(s.guard))
                    if not z3.is_true(at(s.body_safe if active else s.exit_safe)):
                        info.setdefault("index_warning", dict(inputs=[xs, 0], endpoints=key))
                        # Negative indices may be valid Python. Never execute a
                        # potentially nonterminating loop after a failed body check.
                        if not active:
                            try:
                                _native(source, s.name, (xs, 0))
                            except subprocess.CalledProcessError as exc:
                                if (exc.stderr or b"").rstrip().endswith(
                                        b"IndexError: list index out of range"):
                                    info.update(status="DISPROVED", evidence=dict(
                                        status="INDEX_ERROR", inputs=[xs, 0], depth=depth))
                                    return
                            except (ValueError, OSError, subprocess.SubprocessError):
                                info["search_inconclusive"] = True
                        break
                    if active:
                        state = tuple(at(e) for e in s.next)
                        continue
                    expected = (next((i for i, v in enumerate(xs) if v == 0), -1)
                                if kind == "first_equal" else
                                sum(x <= 0 if kind == "upper" else x < 0 for x in xs))
                    actual = at(s.result).as_long()
                    if actual != expected:
                        try:
                            if _native(source, s.name, (xs, 0)) != actual:
                                raise ValueError
                        except (ValueError, OSError, subprocess.SubprocessError):
                            info.update(status="CHECK_ERROR", reason="区间程序重放不一致")
                            return
                        info.update(status="DISPROVED", evidence=dict(status="VIOLATION",
                                    inputs=[xs, 0], actual=actual, expected=expected, depth=depth))
                        return
                    break


def analyze(source, spec, bound):
    data = tomllib.loads(spec)
    goal = data.get("interval")
    if (set(data) != {"interval"} or not isinstance(goal, dict)
            or set(goal) != {"goal"} or not isinstance(goal["goal"], str)
            or goal["goal"] not in DESCRIPTIONS):
        raise ValueError("需要 [interval] goal 为 lower、upper 或 first_equal")
    kind = goal["goal"]
    program = parse(source)
    info = dict(status="UNKNOWN", function=program.name, interval=kind, bound=bound, attempts=[],
                api_calls=0, contract={"ensures": "非降序整数列表，" + DESCRIPTIONS[kind]})
    certify(program, kind, info)
    if info["status"] == "PROVED":
        info["proof"] = spec
    else:
        info["search_limit"] = min(8, bound)
        search_errors(source, program, kind, info)
    return info
