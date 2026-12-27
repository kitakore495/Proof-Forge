"""Countermodel-guided minimum-cardinality strengthening for a fixed Loop.

Partially evaluate each failed VC on its integer model, leaving only switches
for the extra predicates. Every correct conjunction must satisfy every cut.
"""
import ast

import z3

from .feedback import state, state_inputs
from .strengthen import eligible
from .symbolic import formula
from .synthesis import attempt

MAX_ROUNDS = 64


def conjunction(base, pool, indices):
    # Reparse each component before composing: comments cannot eat a suffix.
    parts = [base] + [pool[i]["text"] for i in indices]
    return " and ".join("(" + ast.unparse(ast.parse(p.strip(), mode="eval")) + ")" for p in parts)


class Space:
    def __init__(self, loop, pool):
        self.switches = [z3.FreshBool("use") for _ in pool]
        self.symbols = loop.inputs + loop.state
        env = {str(x): x for x in self.symbols}
        atoms = [formula({"invariant": f["text"]}, "invariant", env) for f in pool]
        combined = z3.And(loop.invariant, *(z3.Implies(s, a)
                                          for s, a in zip(self.switches, atoms)))
        loop.validate()
        self.vcs = loop.conditions_for(combined)
        self.solver = z3.Solver()
        self.cuts = []

    def learn(self, sample):
        """Only ground integer assignments enter the replayable lower bound."""
        name, values = sample["obligation"], sample["values"]
        if (name not in self.vcs or not isinstance(values, dict)
                or set(values) != {str(x) for x in self.symbols}
                or any(type(x) is not int for x in values.values())):
            raise ValueError("invalid countermodel")
        pairs = [(x, z3.IntVal(values[str(x)])) for x in self.symbols]
        cut = z3.simplify(z3.substitute(self.vcs[name], *pairs))
        chosen = sample["choice"]
        if (not isinstance(chosen, list) or any(type(i) is not int or not 0 <= i < len(self.switches)
                                               for i in chosen)):
            raise ValueError("invalid choice")
        fixed = [(s, z3.BoolVal(i in chosen)) for i, s in enumerate(self.switches)]
        if not z3.is_false(z3.simplify(z3.substitute(cut, *fixed))):
            raise ValueError("sample does not refute the stated choice")
        self.solver.add(cut)
        self.cuts.append(cut)

    def conflict(self, remaining):
        """Deletion shrinking. SAT witnesses survive subsequent deletions."""
        checker = z3.Solver()
        keep = list(range(len(self.cuts)))
        escapes = []
        for i in keep.copy():
            checker.set(timeout=remaining())
            status = checker.check(*(self.cuts[j] for j in keep if j != i))
            if status == z3.unknown:
                return None
            if status == z3.unsat:
                keep.remove(i)
            else:
                model = checker.model()
                escapes.append([j for j, x in enumerate(self.switches)
                                if z3.is_true(model.eval(x, model_completion=True))])
        return dict(indices=keep, escapes=escapes)

    def check_conflict(self, core, ms):
        ids, escapes = core["indices"], core["escapes"]
        if (not isinstance(ids, list) or not ids or not isinstance(escapes, list)
                or len(ids) != len(escapes)
                or any(type(i) is not int or not 0 <= i < len(self.cuts) for i in ids)
                or ids != sorted(set(ids))):
            raise ValueError("invalid conflict indices")
        checker = z3.Solver()
        checker.set(timeout=ms)
        if checker.check(*(self.cuts[i] for i in ids)) != z3.unsat:
            raise ValueError("insufficient conflict")
        for omitted, choice in zip(ids, escapes):
            if (not isinstance(choice, list)
                    or any(type(i) is not int or not 0 <= i < len(self.switches) for i in choice)
                    or choice != sorted(set(choice))):
                raise ValueError("invalid witness")
            fixed = [(s, z3.BoolVal(i in choice)) for i, s in enumerate(self.switches)]
            for j in ids:
                value = z3.simplify(z3.substitute(self.cuts[j], *fixed))
                if not (z3.is_false(value) if j == omitted else z3.is_true(value)):
                    raise ValueError("invalid deletion witness")

    def select(self, size, ms):
        self.solver.set(timeout=ms)
        limit = z3.AtMost(*self.switches, size) if self.switches else z3.BoolVal(size >= 0)
        status = self.solver.check(limit)
        if status != z3.sat:
            return str(status), []
        model = self.solver.model()
        return "sat", [i for i, x in enumerate(self.switches)
                       if z3.is_true(model.eval(x, model_completion=True))]


def observations(loop, trace, indices):
    """Present actual initial or successor states, never unused VC variables."""
    rows = []
    for i in indices:
        sample = trace["samples"][i]
        kind, values = sample["obligation"], sample["values"]
        row = dict(kind=kind, inputs=state_inputs(loop, values),
                   before=state(loop, loop.init if kind == "init" else loop.state, values))
        if kind in ("preserve", "decrease"):
            row["after"] = state(loop, loop.step, values)
        rows.append(row)
    return rows


def compose(fn, contract, seed, pool, remaining, *, reuse=()):
    """Reuse only ground assignments. Rebuild each cut in the NEW space.

    Previously selected indices must still denote the same facts. No old
    UNSAT result, Boolean cut or minimum bound is imported.
    """
    if not eligible(seed.report) or len(pool) > 64:
        raise ValueError("composition requires an inductive exit-only seed and at most 64 facts")
    space = Space(seed.model, pool)
    trace = dict(base=seed.invariant, rank=seed.rank, pool=pool, samples=[], rounds=0)
    if len(reuse) > MAX_ROUNDS * 5:
        raise ValueError("too many archived samples")
    for sample in reuse:
        space.learn(sample)
        trace["samples"].append(sample)
    if reuse:
        trace["reused"] = len(reuse)
    trial, selected, size = seed, [], 0
    for iteration in range(MAX_ROUNDS + 1):
        trace["rounds"] += 1
        if trial.report.verdict == "PROVED":
            trace.update(outcome="minimum", chosen=selected)
            return trial, trace
        if iteration == MAX_ROUNDS:
            break
        evidence = False
        for name, check in trial.report.checks.items():
            if check.status != "sat":
                continue
            # Free variables absent from this VC can be completed arbitrarily.
            values = {str(x): check.assignment.get(str(x), 0) for x in space.symbols}
            sample = dict(obligation=name, values=values, choice=selected)
            if sample not in trace["samples"]:
                if len(trace["samples"]) >= MAX_ROUNDS * 5:
                    trace["outcome"] = "round_limit"
                    return None, trace
                space.learn(sample)
                trace["samples"].append(sample)
            evidence = True
        if not evidence:
            trace["outcome"] = "solver_unknown"
            return None, trace
        while size <= len(pool):
            status, selected = space.select(size, remaining())
            if status == "sat":
                break
            if status != "unsat":
                trace["outcome"] = "solver_unknown"
                return None, trace
            size += 1
        else:
            trace["outcome"] = "exhausted"
            core = space.conflict(remaining)
            if core:
                trace["conflict"] = core
            return None, trace
        # Rebuild from the original source IR and the unmodified contract.
        trial = attempt(fn, contract, conjunction(seed.invariant, pool, selected),
                        seed.rank, remaining())
    trace["outcome"] = "round_limit"
    return None, trace


def replay_bound(fn, contract, trace, size, timeout_ms):
    """Rule out all conjunctions with at most size additions."""
    pool = trace["pool"]
    if (not isinstance(pool, list) or len(pool) > 64 or not 0 <= size <= len(pool)
            or not isinstance(trace["samples"], list) or len(trace["samples"]) > MAX_ROUNDS * 5):
        raise ValueError("invalid search evidence")
    seed = attempt(fn, contract, trace["base"], trace["rank"], timeout_ms)
    if not eligible(seed.report):
        raise ValueError("cannot validate original seed")
    space = Space(seed.model, pool)
    for sample in trace["samples"]:
        space.learn(sample)
    if "conflict" in trace:
        space.check_conflict(trace["conflict"], timeout_ms)
    status, _ = space.select(size, timeout_ms)
    if status != "unsat":
        raise ValueError("lower bound unconfirmed")


def replay_minimum(fn, contract, trace, timeout_ms):
    """Recreate the proof and rule out ALL strictly smaller subsets at once."""
    pool, chosen = trace["pool"], trace["chosen"]
    if (trace["outcome"] != "minimum" or not isinstance(pool, list) or not 1 <= len(pool) <= 64
            or not isinstance(chosen, list) or not chosen
            or any(type(i) is not int or not 0 <= i < len(pool) for i in chosen)
            or chosen != sorted(set(chosen)) or len(trace["samples"]) > MAX_ROUNDS * 5):
        raise ValueError("invalid minimum claim")
    replay_bound(fn, contract, trace, len(chosen)-1, timeout_ms)
    return attempt(fn, contract, conjunction(trace["base"], pool, chosen), trace["rank"], timeout_ms)
