"""Two read-only scans composed through an arbitrary frozen selection.

The first proof supplies coverage or exact selection. The second is stronger
than required: verify counting for any selected value and any input stream.
"""
import ast
from dataclasses import dataclass
from itertools import permutations
import subprocess

import z3

from . import affine
from .core import query
from .counterexample import _native
from .frequency import read_goal
from .frontend import block, integer
from .sequence import (ExtremumAssignments, ParallelAssignments, loop_item,
                       prefix, scan_function)
from .symbolic import execute, term


@dataclass
class Scans:
    name: str
    arr: str
    initial: dict
    first: tuple
    bridge: tuple
    second: tuple
    tail: tuple
    result: object
    length: str
    scales: tuple

    def start(self, head):
        env = {}
        for name, value in self.initial.items():
            env[name] = head if value is None else term(value, env)
        return env

    def finish(self, env, size):
        return term(self.result, execute(self.tail, {**env, self.length: size}))


def parse(source, goal):
    fn, arr = scan_function(source)
    indices = [i for i, stmt in enumerate(fn.body) if isinstance(stmt, ast.For)]
    if len(indices) != 2:
        raise ValueError("需要两次依次遍历同一只读列表")
    a, b = indices
    names = {node.id for node in ast.walk(fn) if isinstance(node, ast.Name)} | {arr, fn.name}
    length = "_pf_size"
    while length in names:
        length += "_"
    # Vote units need not be one. Propose strides from literals, then prove
    # both alignment and the bound for each attempted role assignment.
    units = sorted({abs(n.value) for n in ast.walk(fn.body[a]) if isinstance(n, ast.Constant)
                    and type(n.value) is int and 1 < abs(n.value) <= 10000})
    scales = tuple(sign * unit for unit in [1, *units[:5]] for sign in (1, -1))
    initial, item, body = prefix(fn, arr, a, goal.allows_empty)
    if not initial:
        raise ValueError("请在第一轮前初始化状态")
    loop = fn.body[b]
    other = loop_item(loop, arr)
    # No implicit last item, loop temporaries or uninitialized variables cross phases.
    bridge, state = block(fn.body[a+1:b], set(initial))
    if other in state:
        raise ValueError("第二轮的元素变量不能覆盖已有状态")
    ParallelAssignments(fn).visit(loop)
    if names.isdisjoint({"min", "max"}):
        ExtremumAssignments().visit(loop)
    body2, _ = block(loop.body, state | {other})

    class Size(ast.NodeTransformer):
        def visit_Call(self, node):
            if ("len" not in names_bound and isinstance(node.func, ast.Name)
                    and node.func.id == "len" and len(node.args) == 1 and not node.keywords
                    and isinstance(node.args[0], ast.Name) and node.args[0].id == arr):
                return ast.copy_location(ast.Name(id=length, ctx=ast.Load()), node)
            raise ValueError("遍历后只允许调用未遮蔽的 len(输入列表)")

    names_bound = {arr, fn.name} | {n.id for n in ast.walk(fn)
                                    if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    tail = [Size().visit(stmt) for stmt in fn.body[b+1:]]
    post, final = block(tail[:-1], state | {length})
    result = integer(tail[-1].value, final)
    return Scans(fn.name, arr, initial, (item, body), bridge, (other, body2), post, result, length, scales)


def step(loop, env, x):
    item, body = loop
    updated = execute(body, {**env, item: x})
    return {k: updated[k] for k in env}


def fresh(names):
    return {k: z3.FreshInt("state") for k in names}


def discharge(checks, obligations):
    for name, bad in obligations:
        checks[name] = query(bad, 700).status
        if checks[name] != "unsat":
            return False
    return True


def selections(program, goal, info):
    """Propose relations by state roles. Never match a function name or loop syntax."""
    head, x, v, score = z3.Ints("first_element next_element tracked score")
    base = program.start(head)
    state = fresh(base)
    after = step(program.first, state, x)
    if not goal.allows_empty:
        base = step(program.first, base, head)
        for key in state:
            proof = dict(key=key, checks={}, principle="fold")
            info["attempts"].append(proof)
            if discharge(proof["checks"], [
                ("init", base[key] != head),
                ("preserve", after[key] != goal.fold(state[key], x)),
            ]):
                yield proof
        return

    # For each arbitrary value v the score is q*count(v)-p*length.
    # Only a strictly positive score matters. Search for an upper bound
    # piecewise on whether v equals the current candidate.
    delta = goal.q - goal.p
    for key, weight in permutations(state, 2):
        for scale in program.scales:
            if len(info["attempts"]) >= 64:
                info["truncated"] = True
                return

            def relation(env, s):
                w = env[weight] if scale > 0 else -env[weight]
                cap = z3.If(env[key] == v, delta*w, -delta*w)
                return z3.And(w >= 0, w % abs(scale) == 0, abs(scale)*s <= cap)

            hyp = relation(state, score)
            proof = dict(key=key, weight=weight, scale=scale, checks={}, principle="coverage")
            info["attempts"].append(proof)
            if discharge(proof["checks"], [
                ("init", z3.Not(relation(base, z3.IntVal(0)))),
                ("preserve", z3.And(hyp, z3.Not(relation(
                    after, score + z3.If(x == v, delta, -goal.p))))),
                ("coverage", z3.And(hyp, score > 0, state[key] != v)),
            ]):
                yield proof


def count_proof(program, goal, proof):
    """Infer and independently recheck affine relations with ghost key/count/size."""
    origin = fresh(program.initial)
    # A scalar proven to count first-pass iterations can be transported as
    # the complete list length. This fact is not assumed from its name.
    start = program.start(z3.FreshInt("head"))
    probe = step(program.first, origin, z3.FreshInt("item"))
    total = z3.FreshInt("total")
    proof["lengths"] = []
    for name in list(origin)[:12]:
        if query(z3.Or(start[name] != 0, probe[name] != origin[name]+1), 300).status == "unsat":
            proof["lengths"].append(name)
    for name in proof["lengths"]:
        origin[name] = total
    initial = execute(program.bridge, origin)
    state = fresh(initial)
    key, count, size, x = z3.Ints("selected matches processed element")
    after = step(program.second, state, x)
    zero = z3.IntVal(0)
    frozen = [key, total]
    saved = [origin[proof["key"]], total]
    ghosts = ["@key", "@total"]
    exit_fact = z3.BoolVal(True)
    if proof["principle"] == "coverage":
        # Instantiate the universal first-pass bound at v = final key.
        # Matches refer to the SAME list only upon completion of the rescan.
        scale = proof["scale"]
        weight = z3.FreshInt("frozen_weight")
        frozen.append(weight)
        saved.append(origin[proof["weight"]])
        ghosts.append("@weight")
        w = weight if scale > 0 else -weight
        exit_fact = z3.And(w >= 0, abs(scale)*(goal.q*count - goal.p*total) <= (goal.q-goal.p)*w)
    entry = (*initial.values(), *saved, zero, zero)
    current = (*state.values(), *frozen, count, size)
    following = (*after.values(), *frozen, count + z3.If(x == key, 1, 0), size + 1)

    def check(formula):
        solver = z3.Solver()
        solver.set(timeout=400)
        solver.add(formula)
        status = solver.check()
        if status == z3.unknown:
            raise TimeoutError
        return solver.model() if status == z3.sat else None

    try:
        rows = affine.infer_rows(current, z3.BoolVal(True), entry, z3.BoolVal(True), following, check)
    except TimeoutError:
        proof["checks"]["infer"] = "unknown"
        return False

    labels = [z3.Int(name) for name in (*state, *ghosts, "@hits", "@size")]
    proof["relations"] = [affine.render(row, labels) for row in rows]

    def inv(values):
        hits, length = values[-2:]
        return z3.And(hits >= 0, hits <= length, *affine.equations(rows, values))

    result = program.finish(state, size)
    return discharge(proof["checks"], [
        ("bridge", z3.Not(inv(entry))),
        ("count", z3.And(inv(current), z3.Not(inv(following)))),
        ("return", z3.And(inv(current), exit_fact, size == total, size >= (0 if goal.allows_empty else 1),
                          result != goal.output(key, count, size))),
    ])


def refute(program, goal, source, limit, info):
    xs = [z3.Int(f"input_{i}") for i in range(limit+1)]
    first = program.start(xs[0])
    for n in range(limit+1):
        if n:
            first = step(program.first, first, xs[n-1])
        elif not goal.allows_empty:
            continue
        state = execute(program.bridge, first)
        for x in xs[:n]:
            state = step(program.second, state, x)
        result = program.finish(state, z3.IntVal(n))
        target = goal.symbolic(xs[:n])
        bad = query(result != target, 600)
        if bad.status != "sat":
            if bad.status != "unsat":
                info["search_inconclusive"] = True
            continue
        values = [bad.assignment.get(str(x), 0) for x in xs[:n]]
        pairs = [(x, z3.IntVal(t)) for x, t in zip(xs, values)]

        def concrete(expr):
            return z3.simplify(z3.substitute(expr, *pairs) if pairs else expr).as_long()

        try:
            actual = _native(source, program.name, (values,))
            expected = goal.expected(values)
            if actual != concrete(result) or expected != concrete(target) or actual == expected:
                raise ValueError
        except (ValueError, OSError, subprocess.SubprocessError, z3.Z3Exception):
            info.update(status="CHECK_ERROR", reason="两轮统计重放失败或结果不一致")
            return
        info.update(status="DISPROVED", evidence=dict(status="VIOLATION", inputs=[values],
                    actual=actual, expected=expected, depth=2*n, length=n))
        return


def analyze(source, spec, bound):
    goal = read_goal(spec)
    program = parse(source, goal)
    info = dict(function=program.name, parameters=[program.arr], frequency=goal.selector,
                contract={"ensures": goal.description}, status="UNKNOWN", api_calls=0,
                attempts=[], steps=[], bound=bound, termination=True)
    for proof in selections(program, goal, info):
        info["selection_proved"] = True
        if count_proof(program, goal, proof):
            info.update(status="PROVED", proof=goal.spec(), selected_passes=proof)
            return info
    info["search_limit"] = min(bound, 8)
    refute(program, goal, source, info["search_limit"], info)
    return info
