"""Evidence-directed repair of termination arguments for partially proved loops."""
from itertools import islice
from time import monotonic

import z3

from .feedback import at, describe
from .interpreter import run, StepLimit
from .ir import While
from .synthesis import attempt, contract_only, eliminate, ranks, templates
from .symbolic import formula, read_spec


class Stop(Exception):
    """An inconclusive solver call cannot justify accepting a candidate."""


class Budget:
    def __init__(self, ms):
        self.deadline = monotonic() + ms / 1000
        self.calls = 0

    def check(self, expr):
        left = int((self.deadline - monotonic()) * 1000)
        if left < 1:
            raise Stop("timeout")
        self.calls += 1
        solver = z3.Then("simplify", "solve-eqs", "smt").solver()
        solver.set(timeout=left)
        solver.add(expr)
        status = solver.check()
        if status == z3.unknown:
            raise Stop(solver.reason_unknown())
        return solver.model() if status == z3.sat else None


def probe(fn, model, steps, budget):
    """Find a reachable *rank* violation without assuming a candidate invariant."""
    current = model.init
    path = [model.pre]
    for depth in range(steps):
        pairs = tuple(zip(model.state, current, strict=True))
        path.append(z3.substitute(model.guard, *pairs))
        nxt = tuple(z3.FreshInt("next") for _ in current)
        for symbol, expr in zip(nxt, model.step, strict=True):
            path.append(symbol == z3.substitute(expr, *pairs))
        rank = z3.substitute(model.rank, *pairs)
        future = z3.substitute(model.rank, *zip(model.state, nxt, strict=True))
        witness = budget.check(z3.And(*path, z3.Or(rank < 0, future >= rank)))
        if witness is None:
            current = nxt
            continue

        def number(term):
            return witness.eval(term, model_completion=True).as_long()

        inputs = {p: number(x) for p, x in zip(fn.params, model.inputs, strict=True)}
        old = {"old_" + p: v for p, v in inputs.items()}
        trace = []
        try:
            run(fn, *inputs.values(), max_iterations=depth + 1,
                trace=lambda line, i, state: trace.append(state))
        except StepLimit:
            pass  # The next loop head suffices, even for nonterminating executions.
        names = [s.decl().name() for s in model.state]
        before = dict(zip(names, map(number, current)))
        after = dict(zip(names, map(number, nxt)))
        if (len(trace) != depth + 2 or not z3.is_true(at(model.pre, old))
                or any(trace[depth].get(k) != v for k, v in before.items())
                or any(trace[depth + 1].get(k) != v for k, v in after.items())):
            raise ValueError("符号转移与 IR 重放不一致，停止修订")
        a = at(model.rank, {**before, **old}).as_long()
        b = at(model.rank, {**after, **old}).as_long()
        if a >= 0 and b < a:
            raise ValueError("IR 复核未能重现度量失败")
        return dict(status="RANK_WITNESS", step=depth + 1, inputs=inputs,
                    before=before, after=after, rank_before=a, rank_after=b)
    return dict(status="NO_WITNESS_WITHIN_BOUND", steps=steps)


def strengthen(model, env, names, old, budget):
    pool = {s: formula({"invariant": s}, "invariant", env)
            for s in islice(templates(names, old), 64)}
    eliminate(model, pool, budget.check, [])
    extra = [s for s, term in pool.items()
             if budget.check(z3.And(model.pre, model.invariant, z3.Not(term))) is not None]
    return " and ".join(extra)


def change_rank(model, invariant, env, names, old, budget):
    active = z3.And(model.pre, model.guard, formula({"invariant": invariant}, "invariant", env))
    for text in islice(ranks(names, old), 32):
        value = formula({"rank": text}, "rank", env)
        nxt = z3.substitute(value, *zip(model.state, model.step, strict=True))
        if budget.check(z3.And(active, z3.Or(value < 0, nxt >= value))) is None:
            return text
    return None


STRATEGIES = ("guided", "rank", "strengthen", "both", "fixed", "rank-first", "facts-first")


def repair(fn, text, *, strategy="guided", steps=8, rounds=2, timeout_ms=5000):
    """Return the last fully verified proof or the untouched original attempt."""
    if strategy not in STRATEGIES or not 0 <= steps <= 64 or not 1 <= rounds <= 3:
        raise ValueError("修订策略或预算无效")
    if not 1 <= timeout_ms <= 2147483647:
        raise ValueError("超时范围无效")
    if not any(isinstance(stmt, While) for stmt in fn.body):
        raise ValueError("终止性修订需要一个循环")
    contract = contract_only(text)
    proof = read_spec(text, True)["proof"]
    inv, rank = proof["invariant"], proof["rank"]
    seed = attempt(fn, contract, inv, rank, timeout_ms)
    model = seed.model
    info = dict(strategy=strategy, original=seed.report.verdict,
                failures=describe(model, seed.report), probe=None, rounds=[], search_calls=0)
    if seed.report.verdict != "UNKNOWN" or not seed.report.partial:
        info["stop"] = "ALREADY_PROVED" if seed.report.verdict == "PROVED" else "NEED_PARTIAL_PROOF"
        return seed, info
    if not any(c.status == "sat" for c in seed.report.checks.values()):
        info["stop"] = "SOLVER_INCONCLUSIVE"
        return seed, info
    env = {s.decl().name(): s for s in model.inputs + model.state}
    names = tuple(s.decl().name() for s in model.state)
    old = tuple(s.decl().name() for s in model.inputs)
    budget = Budget(timeout_ms)
    try:
        if strategy == "guided":
            info["probe"] = probe(fn, model, steps, budget)
            if info["probe"]["status"] == "RANK_WITNESS":
                actions = ["rank", "both"]
            else:
                actions = ["strengthen", "both"]
        elif strategy in ("rank-first", "facts-first"):
            actions = ["rank" if strategy == "rank-first" else "strengthen", "both"]
        elif strategy == "fixed":
            actions = ["rank", "strengthen", "both"]
        else:
            actions = [strategy]
        extra = None
        for action in actions[:rounds]:
            event = {"action": action}
            info["rounds"].append(event)
            candidate_inv, candidate_rank = inv, rank
            if action != "rank":
                if extra is None:
                    extra = strengthen(model, env, names, old, budget)
                if extra:
                    candidate_inv = f"({inv}) and ({extra})"
                elif action == "strengthen":
                    event["outcome"] = "NO_NEW_FACT"
                    continue
            if action != "strengthen":
                candidate_rank = change_rank(model, candidate_inv, env, names, old, budget)
                if candidate_rank is None:
                    event["outcome"] = "NO_RANK_FOUND"
                    continue
            trial = attempt(fn, contract, candidate_inv, candidate_rank, timeout_ms)
            event.update(invariant=candidate_inv, rank=candidate_rank,
                         outcome=trial.report.verdict, failures=describe(trial.model, trial.report))
            if trial.report.verdict == "PROVED":
                info["stop"] = "RECHECKED"
                return trial, info
        info["stop"] = "NO_PROOF"
    except Stop as exc:
        info["stop"] = "INCONCLUSIVE"
        info["reason"] = str(exc)
    finally:
        info["search_calls"] = budget.calls
    return seed, info
