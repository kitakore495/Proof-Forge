"""Induction over prefixes of finite integer lists. No unfolding bound on proofs."""
import ast
import json
import subprocess
import tomllib
from itertools import permutations

import z3

from . import ranges, relations
from .core import query
from .counterexample import _native
from .frontend import block, integer
from .ir import Expr
from .symbolic import execute, term
from .stream import Stream


GOALS = {
    "profit": "非空整数价格列表，最多交易一次，先买后卖，不交易收益为 0，返回最大利润",
    "maximum": "非空整数列表，返回最大元素",
    "sum": "整数列表，返回所有元素之和，空列表返回 0",
    "nonempty": "非空整数列表，返回最大连续子数组和，必须选至少一个元素",
    "segment": "整数列表，返回最大连续子数组和，允许空段，空段和为 0",
}
GAPS = {f"gap{k}": k for k in range(4)}
GOALS.update({key: f"一行整数（可为空），选中两项之间至少跳过 {k} 项，"
                    "求选中项的最大总和，可以一项也不选，得 0"
              for key, k in GAPS.items()})
EMPTY = {"sum", "segment", *GAPS}


def expected(kind, xs):
    if not xs and kind not in EMPTY:
        raise ValueError("这个目标要求非空列表")
    if kind in GAPS:
        # Independent oracle: group choices by their last selected index.
        ends = []
        for i, value in enumerate(xs):
            ends.append(value + max([0] + ends[:max(0, i - GAPS[kind])]))
        return max([0] + ends)
    if kind == "profit":
        return max([0] + [b - a for i, a in enumerate(xs) for b in xs[i+1:]])
    if kind == "nonempty":
        return max(sum(xs[i:j]) for i in range(len(xs)) for j in range(i+1, len(xs)+1))
    if kind == "segment":
        return max([0] + [sum(xs[i:j]) for i in range(len(xs)) for j in range(i+1, len(xs)+1)])
    if kind == "maximum":
        return max(xs)
    if kind == "sum":
        return sum(xs)
    raise ValueError("未知列表目标")


def initial_reference(kind, first):
    zero = z3.IntVal(0)
    if kind in GAPS:
        return (zero,) * (GAPS[kind] + 1)
    return {"profit": (first, zero), "maximum": (first,), "sum": (zero,),
            "segment": (zero, zero), "nonempty": (first, first)}[kind]


def reference(kind, prev, x):
    high = lambda a, b: z3.If(a > b, a, b)
    if kind in GAPS:
        return (*prev[1:], high(prev[-1], prev[0] + x))
    if kind == "profit":
        low, best = prev
        return z3.If(x < low, x, low), high(best, x - low)
    if kind == "maximum":
        return (high(prev[0], x),)
    if kind == "sum":
        return (prev[0] + x,)
    tail = high(x if kind == "nonempty" else 0, prev[0] + x)
    return tail, high(prev[1], tail)


class ParallelAssignments(ast.NodeTransformer):
    """Evaluate all scalar right-hand sides before updating any user name."""

    def __init__(self, fn):
        self.used = {n.id for n in ast.walk(fn) if isinstance(n, ast.Name)}
        self.used.update(a.arg for a in fn.args.args)

    def visit_Assign(self, node):
        if (len(node.targets) != 1 or not isinstance(node.targets[0], ast.Tuple)
                or not isinstance(node.value, ast.Tuple)):
            return node
        targets, values = node.targets[0].elts, node.value.elts
        if (not targets or len(targets) != len(values)
                or not all(isinstance(t, ast.Name) for t in targets)):
            raise ValueError("同时赋值需要等长的变量名和整数表达式")
        before, after = [], []
        for target, value in zip(targets, values):
            temp = "_pf_tmp"
            while temp in self.used:
                temp += "_"
            self.used.add(temp)
            before.append(ast.Assign([ast.Name(temp, ast.Store())], value))
            after.append(ast.Assign([target], ast.Name(temp, ast.Load())))
        return [ast.fix_missing_locations(ast.copy_location(s, node)) for s in before + after]


class ExtremumAssignments(ast.NodeTransformer):
    """Lower scalar assignments like best = max(best, price - low)."""

    def visit_Assign(self, node):
        call = node.value
        if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                and call.func.id in ("min", "max") and not call.keywords and len(call.args) == 2):
            return node
        a, b = call.args
        op = ast.Lt() if call.func.id == "min" else ast.Gt()
        branch = ast.If(ast.Compare(a, [op], [b]), [ast.Assign(node.targets, a)],
                        [ast.Assign(node.targets, b)])
        return ast.fix_missing_locations(ast.copy_location(branch, node))


def scan_function(source, *, parameters=False, returns=("int",)):
    tree = ast.parse(source)
    compile(tree, "<scan>", "exec")
    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef):
        raise ValueError("请只提供一个列表函数")
    fn = tree.body[0]
    args = fn.args
    if (fn.decorator_list or getattr(fn, "type_params", ()) or not args.args
            or (not parameters and len(args.args) != 1)
            or any(a.annotation and ast.unparse(a.annotation) != "int" for a in args.args[1:])
            or args.posonlyargs or args.defaults or args.vararg or args.kwarg or args.kwonlyargs
            or (fn.returns and ast.unparse(fn.returns) not in returns)
            or (args.args[0].annotation and ast.unparse(args.args[0].annotation) != "list[int]")):
        raise ValueError("参数须为整数列表及本模式支持的整数参数，返回类型仅允许 " + "、".join(returns))
    arr = args.args[0].arg
    extra = {a.arg for a in args.args[1:]}
    if extra & {"len", "sum", "enumerate"} or any(
            isinstance(n, ast.Name) and n.id in extra and isinstance(n.ctx, ast.Store)
            for n in ast.walk(fn)):
        raise ValueError("外部整数参数必须只读，不得遮蔽内置函数")
    if not isinstance(fn.body[-1], ast.Return) or fn.body[-1].value is None:
        raise ValueError("需要在函数末尾返回整数")
    if any(isinstance(n, ast.Name) and n.id == arr and isinstance(n.ctx, ast.Store)
           for n in ast.walk(fn)):
        raise ValueError("不能覆盖输入列表")
    return fn, arr


def loop_item(loop, arr):
    if (loop.orelse or not isinstance(loop.iter, ast.Name) or loop.iter.id != arr
            or not isinstance(loop.target, ast.Name) or loop.target.id == arr):
        raise ValueError("只支持只读列表的顺序遍历")
    return loop.target.id


def prefix(fn, arr, index, allow_empty):
    loop = fn.body[index]
    item = loop_item(loop, arr)
    initial = {}
    setup = []
    for stmt in fn.body[:index]:
        if (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
                and isinstance(stmt.targets[0], ast.Tuple) and isinstance(stmt.value, ast.Tuple)):
            lhs, rhs = stmt.targets[0].elts, stmt.value.elts
            if (not lhs or len(lhs) != len(rhs)
                    or not all(isinstance(x, ast.Constant) and type(x.value) is int for x in rhs)):
                raise ValueError("循环前同时初始化只允许等长的整数常量")
            setup.extend(ast.Assign([a], b) for a, b in zip(lhs, rhs))
        else:
            setup.append(stmt)
    for stmt in setup:
        if (not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1
                or not isinstance(stmt.targets[0], ast.Name) or stmt.targets[0].id == item
                or stmt.targets[0].id in initial):
            raise ValueError("循环前仅支持标量初始化")
        value = stmt.value
        if (isinstance(value, ast.Subscript) and isinstance(value.value, ast.Name)
                and value.value.id == arr and isinstance(value.slice, ast.Constant)
                and type(value.slice.value) is int and value.slice.value == 0):
            if allow_empty:
                raise ValueError("允许空列表时不能读取首元素")
            expr = None
        else:
            expr = integer(value, set(initial))
        initial[stmt.targets[0].id] = expr
    bound_names = {arr, fn.name} | {n.id for n in ast.walk(fn)
                                    if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    ParallelAssignments(fn).visit(loop)
    if bound_names.isdisjoint({"min", "max"}):
        ExtremumAssignments().visit(loop)
    body, _ = block(loop.body, set(initial) | {item})
    return initial, item, body


def parse_scan(source, kind):
    fn, arr = scan_function(source)
    if len(fn.body) < 3 or not isinstance(fn.body[-2], ast.For):
        raise ValueError("需要初始化、for 元素 in 列表、末尾 return")
    initial, item, body = prefix(fn, arr, -2, kind in EMPTY)
    value = fn.body[-1].value
    if (isinstance(value, ast.Call) and isinstance(value.func, ast.Name)
            and value.func.id in ("min", "max") and len(value.args) == 2 and not value.keywords):
        op = value.func.id
        if op in (fn.name, arr) or any(isinstance(n, ast.Name) and n.id == op
                                       and isinstance(n.ctx, ast.Store) for n in ast.walk(fn)):
            raise ValueError("不能遮蔽返回表达式中的内置函数")
        result = Expr(value.lineno, op, tuple(integer(arg, set(initial)) for arg in value.args))
    else:
        result = integer(value, set(initial))
    return fn.name, arr, initial, item, body, result


def analyze_scan(source, spec, bound, *, mode="ranges", deepseek=False, candidates=None):
    data = tomllib.loads(spec)
    config = data.get("sequence")
    if set(data) != {"sequence"} or not isinstance(config, dict) or set(config) - {"relations"} not in ({"goal"}, {"compose"}):
        raise ValueError("列表规约需要 goal 或 compose，可附加 relations")
    stream = Stream(config["compose"]) if "compose" in config else None
    kind = "compose" if stream else config["goal"]
    if not stream and (not isinstance(kind, str) or kind not in GOALS):
        raise ValueError("未知列表目标")
    description = ("非空整数列表，返回末项的组合统计 " + stream.roles[-1]
                   if stream else GOALS[kind])
    name, arr, initial, item, body, result = parse_scan(source, kind)

    def start(x):
        env = {}
        for k, expr in initial.items():
            env[k] = x if expr is None else term(expr, env)
        return env, stream.advance(None, x) if stream else initial_reference(kind, x)

    def step(env, ref, x, *, first_item=False):
        after = execute(body, {**env, item: x})
        # Nonempty goals already summarize the first item at initialization.
        if not first_item:
            ref = stream.advance(ref, x) if stream else reference(kind, ref, x)
        return {k: after[k] for k in initial}, ref

    first, x = z3.Ints("scan_first scan_next")
    base, initial_ref = start(first)
    if kind not in EMPTY:
        base, initial_ref = step(base, initial_ref, first, first_item=True)
    variables = {k: z3.FreshInt("acc") for k in initial}
    refs = tuple(z3.FreshInt("ref") for _ in initial_ref)
    after, next_ref = step(variables, refs, x)
    info = dict(function=name, parameters=[arr], contract={"ensures": description},
                sequence=kind, steps=[], api_calls=0, status="UNKNOWN", bound=bound,
                termination=True)
    aliases = relations.labels(kind, initial, stream.roles if stream else None)
    names = (*initial, *aliases)
    info["roles"] = aliases

    def domain(ref):
        facts = stream.facts(ref) if stream else []
        if kind in GAPS:
            facts.append(ref[0] >= 0)
            facts.extend(a <= b for a, b in zip(ref, ref[1:]))
        if kind == "segment":
            facts.append(ref[0] >= 0)
        if kind in ("profit", "segment"):
            facts.append(ref[-1] >= 0)
        return z3.And(*facts)

    def attempt(method, rules, keys=None):
        try:
            parsed = relations.parse_rules(rules, set(names))
        except (ValueError, SyntaxError, RecursionError):
            info["steps"].append(dict(method=method, status="INVALID", reason="关系格式不支持"))
            return False

        def relation(env, ref):
            return z3.And(domain(ref), relations.holds(parsed, env, aliases, ref))

        hyp = relation(variables, refs)
        checks = {}
        for label, bad in (("init", z3.Not(relation(base, initial_ref))),
                           ("preserve", z3.And(hyp, z3.Not(relation(after, next_ref)))),
                           ("return", z3.And(hyp, term(result, variables) != refs[-1]))):
            checks[label] = query(bad, 1000).status
            if checks[label] != "unsat":
                break
        info["steps"].append(dict(method=method, mapping=keys, relations=rules,
                                  checks=checks, status=checks[label]))
        if len(checks) != 3 or checks[label] != "unsat":
            return False
        proof = ("[sequence]\ncompose = " + json.dumps(config["compose"]) + "\n"
                 if stream else f'[sequence]\ngoal = "{kind}"\n')
        proof += "relations = " + json.dumps(rules, ensure_ascii=False) + "\n"
        info.update(status="PROVED", mapping=keys, method=method, relations=rules, proof=proof)
        return True

    if "relations" in data["sequence"]:
        rules = data["sequence"]["relations"]
        relations.parse_rules(rules, set(names))
        if attempt("supplied", rules):
            return info
    if mode == "recheck":
        # Strict replay never replaces failed evidence with a fresh proof.
        info.update(reason="归档前缀关系未通过验证，未搜索替代证明", replay_failed=True)
        return info
    if mode not in ("direct", "affine", "full", "ranges", "finite"):
        raise ValueError("未知的列表验证策略")
    for keys in permutations(initial, len(refs)):
        if attempt("direct", [f"{k} == {r}" for k, r in zip(keys, aliases)], keys):
            return info
        if len(info["steps"]) >= 32:
            break
    equalities = []
    if mode in ("affine", "full", "ranges", "finite"):
        try:
            rules = relations.infer((*base.values(), *initial_ref), (*variables.values(), *refs),
                                    (*after.values(), *next_ref), domain(refs), names)
            equalities = rules
            if rules and attempt("affine", rules):
                return info
        except TimeoutError:
            info["steps"].append(dict(method="affine", status="timeout"))
    if mode in ("full", "ranges", "finite"):
        expr = ast.unparse(ast.parse(source).body[0].body[-1].value)
        for rules in relations.projections(expr, initial, aliases):
            if attempt("projection", rules):
                return info

    if mode in ("ranges", "finite"):
        guard = domain(refs)
        try:
            parsed = relations.parse_rules(equalities, set(names))
        except (ValueError, SyntaxError, RecursionError):
            equalities = []
        else:
            guard = z3.And(guard, relations.holds(parsed, variables, aliases, refs))
        bounds, info["ranges"] = ranges.infer(
            source, names, (*base.values(), *initial_ref), (*variables.values(), *refs),
            (*after.values(), *next_ref), guard, len(refs))
        if bounds:
            rules = list(dict.fromkeys(equalities + bounds))
            if attempt("ranges", rules[:32]):
                return info

        if mode == "ranges" and len(initial) <= 10 and len(aliases) <= 8:
            rules = relations.prune(variables, aliases, (base, initial_ref), (variables, refs),
                                    (after, next_ref), domain(refs))
            if rules and attempt("envelope", rules):
                return info

        # Post-hoc experimental control, never enabled in the default pipeline.
        if mode == "finite":
            discrete = ranges.finite_sets(base, after, guard)
            if discrete and attempt("finite", list(dict.fromkeys(discrete + equalities + bounds))[:32]):
                return info

    # Only refutation is bounded. Check any witness against two concrete executions.
    limit = min(bound, 8)
    xs = [z3.Int(f"element_{i}") for i in range(limit + 1)]
    env, ref = start(xs[0])
    for n in range(limit + 1):
        if n:
            env, ref = step(env, ref, xs[n-1], first_item=n == 1 and kind not in EMPTY)
        elif kind not in EMPTY:
            continue
        out = term(result, env)
        bad = query(out != ref[-1], 500)
        if bad.status != "sat":
            if bad.status != "unsat":
                info["search_inconclusive"] = True
            continue
        values = [bad.assignment.get(str(v), 0) for v in xs[:n]]
        pairs = [(v, z3.IntVal(t)) for v, t in zip(xs, values)]
        concrete = lambda e: z3.simplify(z3.substitute(e, *pairs) if pairs else e).as_long()
        goal = stream.expected(values) if stream else expected(kind, values)
        try:
            actual = _native(source, name, (values,))
        except (OSError, ValueError, subprocess.SubprocessError):
            info.update(status="CHECK_ERROR", reason="原始程序重放未完成")
            return info
        if actual != concrete(out) or goal != concrete(ref[-1]) or actual == goal:
            info.update(status="CHECK_ERROR", reason="原程序、符号执行与独立规约重放不一致")
            return info
        info.update(status="DISPROVED", evidence=dict(status="VIOLATION", inputs=[values],
                                                      actual=actual, expected=goal, depth=n))
        return info
    info["search_limit"] = limit
    def try_features(raw):
        atoms = relations.features(raw, variables)
        stats = info["feature_search"] = dict(atoms=atoms)
        rules = relations.prune(variables, aliases, (base, initial_ref), (variables, refs),
                                (after, next_ref), domain(refs), atoms=atoms, stats=stats)
        if rules:
            attempt("features", rules)

    if candidates is not None:
        obj = json.loads(candidates)
        if isinstance(obj, dict) and set(obj) == {"features"}:
            try_features(obj["features"])
        elif isinstance(obj, dict) and set(obj) == {"relations"}:
            attempt("offline", obj["relations"])
        else:
            raise ValueError("列表候选需要 relations 或 features 数组")
    elif deepseek == "features":
        raw = relations.propose(source, description, initial, aliases, info, expressions=True)
        if raw is not None:
            try:
                try_features(raw)
            except (SyntaxError, ValueError, RecursionError):
                info["proposal_error"] = "模型表达式不符合语法限制"
    elif deepseek:
        rules = relations.propose(source, description, initial, aliases, info)
        if rules is not None:
            attempt("deepseek", rules)
    return info
