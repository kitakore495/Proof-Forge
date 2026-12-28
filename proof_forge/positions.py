"""Induction for existential pair queries on immutable integer lists."""
import z3 as z

from .position_ir import SAVED, parse
from .symbolic import term

INT = z.IntSort()


class Model:
    def __init__(self, scan):
        self.scan = scan
        self.xs = z.FreshConst(z.ArraySort(INT, INT))
        self.params = {name: z.FreshInt() for name in scan.args[1:]}

    def state(self, j):
        s = self.scan
        env = dict(self.params)
        env.update({s.index: j, s.item: self.xs[j]})
        for name, expr in s.aliases:
            env[name] = term(expr, env)
        return env

    def key(self, j):
        return term(self.scan.key, self.state(j))

    def match(self, i, j):
        return term(self.scan.goal, dict(self.params, i=i, j=j, left=self.xs[i], right=self.xs[j]))

    def step(self, j, has, pos):
        s = self.scan
        env = self.state(j)
        key, val = term(s.key, env), term(s.value, env)
        hits = []
        for probe in s.probes:
            if probe.lookup is None:
                hits.append((None, term(probe.guard, env)))
                continue
            read = term(probe.lookup, env)
            env[SAVED] = pos[read]
            taken = has[read]
            if probe.guard is not None:
                taken = z.And(taken, term(probe.guard, env))
            hits.append((read, taken))
        output = tuple(term(x, env) for x in s.pair)
        update = z.Store(pos, key, val)
        if s.keep:
            update = z.If(has[key], pos, update)
        return hits, output, z.Store(has, key, True), update

    def history(self, policy, n, has, pos, v, i):
        # One arbitrary key and index suffice for preservation. Lookup uses
        # the same invariant instantiated at the (possibly different) read key.
        w = pos[v]
        order = {"any": True, "first": w <= i, "last": w >= i}[policy]
        return z.And(
            z.Implies(has[v], z.And(0 <= w, w < n, self.key(w) == v)),
            z.Implies(z.And(0 <= i, i < n, self.key(i) == v), z.And(has[v], order)))

    def obligations(self, policy):
        j, i, v = (z.FreshInt() for _ in range(3))
        has = z.FreshConst(z.ArraySort(INT, z.BoolSort()))
        pos = z.FreshConst(z.ArraySort(INT, INT))
        hits, out, new_has, new_pos = self.step(j, has, pos)
        yield "init", self.history(policy, 0, z.K(INT, False), pos, v, i)
        before = self.history(policy, j, has, pos, v, i)
        yield "preserve", z.Implies(z.And(j >= 0, before),
                                    self.history(policy, j+1, new_has, new_pos, v, i))
        known = z.And(j >= 0, *[self.history(policy, j, has, pos, read, i)
                                for read, _ in hits if read is not None])
        valid_hits = []
        for read, taken in hits:
            if read is None:
                valid = self.match(j, j) if self.scan.allow_same else False
            else:
                w = pos[read]
                valid = z.And(0 <= w, w < j, self.match(w, j))
                if out:
                    valid = z.And(valid, out[0] == w, out[1] == j)
            valid_hits.append(z.Implies(taken, valid))
        yield "hit", z.Implies(known, z.And(*valid_hits))
        hit = z.Or(*[taken for _, taken in hits])
        earlier = i <= j if self.scan.allow_same else i < j
        # Invariant on continuing paths: no earlier endpoint has a solution.
        # Initially vacuous. All new pairs end at j, so this proves both the
        # inductive step and completeness at the final fall-through.
        self.context = (i, j, has, pos, [read for read, _ in hits if read is not None])
        yield "no_miss", z.Implies(z.And(known, 0 <= i, earlier, self.match(i, j)), hit)

    def diagnose(self, m):
        """Project the local failed implication, never label it a program input."""
        i, j, has, pos, reads = self.context
        order = "first" if self.scan.keep else "last"

        def val(t):
            return m.eval(t, model_completion=True).as_long()

        probes = []
        for read in reads:
            present = z.is_true(m.eval(has[read], model_completion=True))
            stronger = self.history(order, j, has, pos, read, i)
            probes.append(dict(key=val(read), saved=val(pos[read]) if present else None,
                               excluded_by_order=z.is_false(m.eval(stronger, model_completion=True))))
        return dict(i=val(i), j=val(j), left=val(self.xs[i]), right=val(self.xs[j]),
                    parameters={k: val(v) for k, v in self.params.items()}, probes=probes)

    def violations(self, bound):
        # Exact unrolling without any history assumptions. Search for the
        # first invalid hit, or a fall-through with a concrete matching pair.
        has, pos = z.K(INT, False), z.K(INT, 0)
        live, seen = z.BoolVal(True), z.BoolVal(False)
        for n in range(1, bound+1):
            j = z.IntVal(n-1)
            hits, out, has, pos = self.step(j, has, pos)
            hit = z.Or(*[taken for _, taken in hits])
            seen = z.Or(seen, *[self.match(z.IntVal(i), j) for i in range(n-1+int(self.scan.allow_same))])
            valid = seen
            if out:
                a, b = out
                valid = z.And(0 <= a, a < b, b < n, self.match(a, b))
            yield n, z.And(live, z.If(hit, z.Not(valid), seen))
            live = z.And(live, z.Not(hit))


def analyze(source, spec, bound):
    import ast
    if sum(isinstance(node, ast.For) for node in ast.walk(ast.parse(source))) == 2:
        from .nested import analyze as nested
        return nested(source, spec, bound)
    scan = parse(source, spec)
    model = Model(scan)
    info = dict(function=scan.name, parameters=list(scan.args), positions=True,
                contract={"ensures": scan.description}, termination=True,
                update="keep" if scan.keep else "overwrite", api_calls=0,
                status="UNKNOWN", steps=[], bound=bound)
    for policy in ("any", "first" if scan.keep else "last"):
        checks = {}
        step = dict(method=policy, checks=checks, status="unsat")
        info["steps"].append(step)
        for name, claim in model.obligations(policy):
            solver = z.Solver()
            solver.set(timeout=1000)
            solver.add(z.Not(claim))
            answer = solver.check()
            checks[name] = str(answer)
            if answer != z.unsat:
                step["status"] = str(answer)
                if name == "no_miss" and answer == z.sat:
                    step["local"] = model.diagnose(solver.model())
                if answer == z.unknown:
                    info["steps"][-1]["reason"] = solver.reason_unknown()
                break
        else:
            info.update(status="PROVED", proof=spec, policy=policy)
            return info
        if "local" in step and not any(p["excluded_by_order"] for p in step["local"]["probes"]):
            # The same assignment refutes the stronger no-miss VC too.
            step["order_insufficient"] = True
            break
    from .position_replay import refute
    refute(source, model, info, min(bound, 8))
    return info
