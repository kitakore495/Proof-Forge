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


def membership(program, proof, exception, joint=False, views=None):
    """Prove provenance for every nonempty prefix, including key changes."""
    x = z3.FreshInt("item")
    key = proof["key"]
    old = fresh(program.initial)
    first = step(program.first, program.start(x), x)
    new = step(program.first, old, x)

    def from_item(value):
        return value == x if exception is None else z3.Or(value == x, value == exception)

    # Greatest stable subset of this finite set of candidate provenance facts.
    # A copy may inherit any retained witness, but never a discarded one.
    pool = [key]
    if joint:
        pool += [k for k in old if k != key][:11]
    aligned = {k: (True, True, True) for k in pool}
    if views is not None:
        # Two probes propose a total observation, never an axiom about the store.
        # Even for a non-affine update the same view must pass both universal
        # checks below. Keep the raw key: the rescan counts that exact value.
        for name in pool[1:]:
            samples = [z3.simplify(z3.substitute(first[name], (x, z3.IntVal(i))))
                       for i in (0, 1)]
            if not all(z3.is_int_value(s) for s in samples):
                continue
            b, one = (s.as_long() for s in samples)
            a = one - b
            if not a or (a == 1 and b == 0):
                continue
            views[name] = dict(scale=a, offset=b)
            # Exact divisibility makes sign changes commute with integer
            # division. Prove it at entry and preserve it alongside provenance.
            aligned[name] = tuple((env[name] - b) % abs(a) == 0
                                  for env in (first, old, new))
            for env in (first, old, new):
                numerator = (env[name] - b) * (1 if a > 0 else -1)
                env[name] = z3.simplify(numerator / abs(a))
        if not views:
            return {"proposal": "empty"}, []
    checks = {}
    for k in pool.copy():
        status = query(z3.Not(z3.And(aligned[k][0], from_item(first[k]))), 500).status
        if status != "unsat":
            if k == key:
                return {"first": status}, []
            pool.remove(k)
        else:
            checks["first:" + k] = status
    while True:
        steps = {}
        for k in pool:
            inherited = z3.Or(from_item(new[k]), *[new[k] == old[t] for t in pool])
            bad = z3.And(*[aligned[t][1] for t in pool],
                         z3.Not(z3.And(aligned[k][2], inherited)))
            status = query(bad, 500).status
            if status != "unsat":
                if k == key:
                    return {**checks, "step": status}, []
                pool.remove(k)
                break  # recheck even the earlier copies against the smaller set
            steps["step:" + k] = status
        else:
            return {**{f"first:{k}": checks[f"first:{k}"] for k in pool}, **steps}, pool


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
    if not discharge(proof["checks"], [
        ("bridge", z3.Not(inv(entry))),
        ("count", z3.And(inv(current), z3.Not(inv(following)))),
    ]):
        return False
    expected = goal.output(key, count, size)
    failure = z3.And(inv(current), exit_fact, size == total,
                     size >= (0 if goal.allows_empty else 1), result != expected)
    bad = query(failure, 700)
    proof["checks"]["return"] = bad.status
    if bad.status != "sat":
        return bad.status == "unsat"
    # The projected exit model need not correspond to any concrete input.
    proof["exit_model"] = dict(zip([str(s) for s in labels],
                                   [bad.assignment.get(str(s)) for s in current]))
    proof["refinements"] = []
    if bad.assignment.get(str(count)) != 0 or bad.assignment.get(str(size), 0) <= 0:
        return False
    # Propose the contract's no-result value only for goals with a sentinel.
    choices = [None, goal.expected([])] if goal.allows_empty else [None]
    modes = ["single", "joint", "decoded"] if len(program.initial) > 1 else ["single"]
    for mode, exception in ((m, e) for m in modes for e in choices):
        joint = mode != "single"
        views = {} if mode == "decoded" else None
        checks, tracked = membership(program, proof, exception, joint, views)
        if views == {}:
            break
        trial = dict(exception=exception, checks=checks, tracked=tracked, joint=joint)
        if views:
            trial["views"] = views
        proof["refinements"].append(trial)
        if any(s != "unsat" for s in checks.values()):
            continue
        fact = z3.Or(size == 0, count > 0)
        if exception is not None:
            fact = z3.Or(fact, key == exception)
        checks["return"] = query(z3.And(failure, fact), 700).status
        if checks["return"] == "unsat":
            proof["membership"] = trial
            proof["checks"]["return"] = "unsat"
            return True
    return False


def diagnose_cut(program, goal, proof, source, limit):
    """Search for a reachable cut and a bad suffix sharing ALL first-pass scalars.

    Diagnostic only. The second list must satisfy the universal score bound
    for the copied state, including integers absent from that list.
    """
    diagnostic = proof["pair_search"] = dict(limit=limit, status="not_found")
    a = [z3.FreshInt("a") for _ in range(limit)]
    b = [z3.FreshInt("b") for _ in range(limit)]
    cut = program.start(a[0])
    real_b = program.start(b[0])
    scale = proof["scale"]
    delta = goal.q - goal.p

    def suffix(state, items):
        env = execute(program.bridge, state)
        for value in items:
            env = step(program.second, env, value)
        return program.finish(env, z3.IntVal(len(items)))

    for n in range(1, limit + 1):
        cut = step(program.first, cut, a[n-1])
        real_b = step(program.first, real_b, b[n-1])
        key = cut[proof["key"]]
        weight = cut[proof["weight"]] * (1 if scale > 0 else -1)
        constraints = [weight >= 0, weight % abs(scale) == 0,
                       abs(scale)*goal.p*n >= delta*weight]
        for value in b[:n]:
            hits = z3.Sum([z3.If(x == value, 1, 0) for x in b[:n]])
            constraints.append(abs(scale)*(goal.q*hits - goal.p*n) <=
                               z3.If(value == key, delta*weight, -delta*weight))
        wrong = suffix(cut, b[:n])
        model = query(z3.And(*constraints, wrong != goal.symbolic(b[:n])), 500)
        if model.status != "sat":
            if model.status != "unsat":
                diagnostic["status"] = model.status
            continue
        pairs = [(x, z3.IntVal(model.assignment.get(str(x), 0))) for x in a[:n]+b[:n]]

        def value(expr):
            return z3.simplify(z3.substitute(expr, *pairs)).as_long()

        try:
            left, right = ([value(x) for x in xs[:n]] for xs in (a, b))
            actual = [_native(source, program.name, (xs,)) for xs in (left, right)]
            expected = [goal.expected(xs) for xs in (left, right)]
            if (actual != expected or actual != [value(suffix(cut, a[:n])),
                                                 value(suffix(real_b, b[:n]))]
                    or value(wrong) == expected[1]):
                raise ValueError
            diagnostic.update(status="witness", length=n, reachable_input=left,
                              other_input=right, shared_cut={k: value(v) for k, v in cut.items()},
                              other_real_cut={k: value(v) for k, v in real_b.items()},
                              actual=actual, expected=expected, hypothetical_result=value(wrong))
        except (ValueError, OSError, subprocess.SubprocessError, z3.Z3Exception):
            diagnostic["status"] = "unconfirmed"
        return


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
            if "membership" in proof and proof["principle"] == "coverage" and bound:
                diagnose_cut(program, goal, proof, source, min(bound, 4))
            info.update(status="PROVED", proof=goal.spec(), selected_passes=proof)
            return info
    info["search_limit"] = min(bound, 8)
    refute(program, goal, source, info["search_limit"], info)
    if info["status"] == "UNKNOWN" and bound:
        for proof in info["attempts"]:
            if "exit_model" in proof and proof["principle"] == "coverage":
                diagnose_cut(program, goal, proof, source, min(bound, 4))
                break
    return info
