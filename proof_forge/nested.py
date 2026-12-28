"""Pure rectangular/triangular pair enumeration over read-only integer arrays."""
import ast
from dataclasses import dataclass

import z3 as z

from .frontend import condition, integer
from .interpreter import evaluate
from .ir import Expr
from .position_ir import contract, named
from .sequence import scan_function
from .symbolic import term

N = "@length"


@dataclass(frozen=True)
class Loop:
    index: str
    start: Expr
    end: Expr


@dataclass(frozen=True)
class Program:
    name: str
    args: tuple
    loops: tuple
    reads: dict
    guard: Expr
    pair: tuple
    goal: Expr
    positive: bool
    allow_same: bool
    description: str


def parse(source, spec):
    fn, arr = scan_function(source, parameters=True, returns=("list[int]", "bool"))
    args = tuple(a.arg for a in fn.args.args)
    kind, allow, goal, desc = contract(spec, args[1:])
    reserved = {fn.name, *args} | {n.id for n in ast.walk(fn)
                                  if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    if reserved & {"len", "range", "enumerate"}:
        raise ValueError("不能遮蔽 len、range 或 enumerate")

    def length(n):
        return (isinstance(n, ast.Call) and named(n.func, "len") and not n.keywords
                and len(n.args) == 1 and named(n.args[0], arr))

    body = fn.body[:-1]
    alias = None
    if len(body) == 2:
        st = body[0]
        if not (isinstance(st, ast.Assign) and len(st.targets) == 1
                and isinstance(st.targets[0], ast.Name) and length(st.value)):
            raise ValueError("循环前仅允许保存列表长度")
        alias = st.targets[0].id
        body = body[1:]
    used = set(args)
    if alias in used:
        raise ValueError("长度变量与参数冲突")
    used.add(alias)
    names = {N}
    reads = {}

    class Size(ast.NodeTransformer):
        def visit_Call(self, node):
            if not length(node):
                raise ValueError("仅支持读取输入列表长度")
            return ast.copy_location(ast.Name(N, ast.Load()), node)

        def visit_Name(self, node):
            if node.id == alias:
                return ast.copy_location(ast.Name(N, ast.Load()), node)
            return node

    loops = []
    for _ in range(2):
        if len(body) != 1 or not isinstance(body[0], ast.For) or body[0].orelse:
            raise ValueError("需要两层纯枚举 for，不能有 else 或状态更新")
        loop = body[0]
        call = loop.iter
        if not isinstance(call, ast.Call) or call.keywords:
            raise ValueError("需要 range 或 enumerate")
        target = loop.target
        item = None
        if (named(call.func, "enumerate") and len(call.args) == 1 and named(call.args[0], arr)
                and isinstance(target, ast.Tuple) and len(target.elts) == 2
                and all(isinstance(t, ast.Name) for t in target.elts)):
            idx, item = (t.id for t in target.elts)
            start, end = Expr(1, "int", value=0), Expr(1, "var", value=N)
        elif (named(call.func, "range") and len(call.args) in (1, 2)
              and isinstance(target, ast.Name)):
            idx = target.id
            bounds = [integer(Size().visit(n), names) for n in call.args]
            start = bounds[0] if len(bounds) == 2 else Expr(1, "int", value=0)
            end = bounds[-1]
        else:
            raise ValueError("需要默认步长的 range 或 enumerate(列表)")
        if idx in used or item is not None and (item in used or item == idx):
            raise ValueError("循环变量不得重名")
        used.add(idx)
        names.add(idx)
        if item:
            used.add(item)
            reads[item] = Expr(1, "var", value=idx)
        loops.append(Loop(idx, start, end))
        body = loop.body
    if not (len(body) == 1 and isinstance(body[0], ast.If) and not body[0].orelse
            and len(body[0].body) == 1 and isinstance(body[0].body[0], ast.Return)):
        raise ValueError("内层仅支持 if 命中后返回")

    class Reads(Size):
        def visit_Subscript(self, node):
            if not named(node.value, arr):
                raise ValueError("只能按下标访问原列表")
            addr = integer(Size().visit(node.slice), names)
            key = "@read" + str(len(reads))
            reads[key] = addr
            return ast.copy_location(ast.Name(key, ast.Load()), node)

    test = Reads().visit(body[0].test)
    guard = condition(test, names | set(args[1:]) | set(reads))
    hit, miss = body[0].body[0].value, fn.body[-1].value
    if kind == "pair":
        if not (isinstance(hit, ast.List) and len(hit.elts) == 2
                and isinstance(miss, ast.List) and not miss.elts):
            raise ValueError("需要返回两个下标，无解返回 []")
        pair = tuple(integer(Size().visit(n), names) for n in hit.elts)
    else:
        if not (isinstance(hit, ast.Constant) and hit.value is (kind == "exists")
                and isinstance(miss, ast.Constant) and miss.value is (kind == "none")):
            raise ValueError("布尔返回与规约不一致")
        pair = ()
    return Program(fn.name, args, tuple(loops), reads, guard, pair, goal, kind != "none", allow, desc)


class Model:
    def __init__(self, scan):
        self.scan = scan
        self.xs = z.FreshConst(z.ArraySort(z.IntSort(), z.IntSort()))
        self.params = {k: z.FreshInt() for k in scan.args[1:]}
        self.n, self.i, self.j = (z.FreshInt() for _ in range(3))

    def valid(self, i, j, n):
        i, j = (z.IntVal(k) if isinstance(k, int) else k for k in (i, j))
        return z.And(0 <= i, i <= j if self.scan.allow_same else i < j, j < n,
                     term(self.scan.goal, dict(self.params, i=i, j=j, left=self.xs[i], right=self.xs[j])))

    def visit(self, a, b, n):
        env = {N: n, **self.params}
        bounds = []
        for loop, value in zip(self.scan.loops, (a, b)):
            bounds.extend((term(loop.start, env) <= value, value < term(loop.end, env)))
            env[loop.index] = value
        addresses = {k: term(expr, env) for k, expr in self.scan.reads.items()}
        env.update({k: self.xs[index] for k, index in addresses.items()})
        out = tuple(term(expr, env) for expr in self.scan.pair)
        return z.And(n >= 0, *bounds), addresses, term(self.scan.guard, env), out

    def safety(self):
        a, b = z.FreshInt(), z.FreshInt()
        domain, reads, hit, out = self.visit(a, b, self.n)
        yield "bounds", z.Implies(domain, z.And(*[z.And(0 <= k, k < self.n) for k in reads.values()]))
        if out:
            valid = self.valid(*out, self.n)
        else:
            valid = z.Or(*[self.valid(u, v, self.n) for u in reads.values() for v in reads.values()])
        yield "hit", z.Implies(z.And(domain, hit), valid)

    def coverage(self, maps=None):
        # One required pair implies at least one successful iteration.
        # Witnesses are sufficient only after checking this implication.
        def reaches(a, b):
            domain, _, hit, _ = self.visit(a, b, self.n)
            return z.And(domain, hit)
        if maps is None:
            a, b = z.FreshInt(), z.FreshInt()
            cover = z.Exists([a, b], reaches(a, b))
        else:
            env = dict(i=self.i, j=self.j, n=self.n)
            cover = z.Or(*[reaches(*(term(integer(ast.parse(t, mode="eval").body, set(env)), env)
                                    for t in pair)) for pair in maps])
        return z.Implies(self.valid(self.i, self.j, self.n), cover)

    def iterations(self, n):
        outer, inner = self.scan.loops
        env = {N: n}
        def values(loop):
            return range(evaluate(loop.start, env), evaluate(loop.end, env))
        if len(values(outer)) > 64:
            raise OverflowError
        for a in values(outer):
            env[outer.index] = a
            if len(values(inner)) > 64:
                raise OverflowError
            for b in values(inner):
                yield a, b

    def concrete(self, xs, params):
        s = self.scan
        count = 0
        for a, b in self.iterations(len(xs)):
            count += 1
            env = {N: len(xs), **params, s.loops[0].index: a, s.loops[1].index: b}
            env.update({k: xs[evaluate(expr, env)] for k, expr in s.reads.items()})
            if evaluate(s.guard, env):
                return ([evaluate(t, env) for t in s.pair] if s.pair else s.positive), count
        return ([] if s.pair else not s.positive), count

    def violations(self, limit):
        for n in range(limit+1):
            valid = z.Or(*[self.valid(i, j, n) for i in range(n) for j in range(i, n)])
            wrong = valid
            for a, b in reversed(list(self.iterations(n))):
                _, _, hit, out = self.visit(z.IntVal(a), z.IntVal(b), z.IntVal(n))
                bad = z.Not(self.valid(*out, n)) if out else z.Not(valid)
                wrong = z.If(hit, bad, wrong)
            yield n, wrong


DIRECT = (("i", "j"), ("j", "i"))


def solve(claim, ms=1000):
    solver = z.Solver()
    solver.set(timeout=ms)
    solver.add(z.Not(claim))
    return str(solver.check())


def analyze(source, spec, bound):
    from .position_replay import refute
    scan = parse(source, spec)
    model = Model(scan)
    checks = {}
    info = dict(status="UNKNOWN", nested=True, positions=True, function=scan.name,
                contract={"ensures": scan.description}, parameters=list(scan.args),
                api_calls=0, termination=True, steps=[], checks=checks, bound=bound)
    for name, claim in model.safety():
        checks[name] = solve(claim)
        if checks[name] != "unsat":
            if name == "bounds":
                info.update(reason="未证明所有访问均为合法非负下标，不重放未经确认的访问", termination=False)
                return info
            break
    else:
        from .projection import aligned
        for label, make in (("direct", lambda: model.coverage(DIRECT)),
                            ("projected", lambda: aligned(model)),
                            ("existential", model.coverage)):
            claim = make()
            if claim is None:
                continue
            checks[label] = solve(claim)
            if checks[label] == "unsat":
                info.update(status="PROVED", proof=spec, policy=label)
                return info
    try:
        refute(source, model, info, min(bound, 8))
    except OverflowError:
        info["search_inconclusive"] = True
    return info
