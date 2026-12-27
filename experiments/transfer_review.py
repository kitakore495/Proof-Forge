"""Same-input exit collisions versus a different-input control. Offline replay."""
import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path

import z3

from experiments.leetcode_ablation import expand, strengthenings
from experiments.patch_review import ask, eligible, fingerprint, judge, run
from experiments.transfer_cases import cases
from proof_forge.core import query
from proof_forge.counterexample import _native
from proof_forge.feedback import at, state
from proof_forge.frontend import parse
from proof_forge.interpreter import run as execute
from proof_forge.synthesis import attempt

MODES = ("single", "control", "pair")


def screen(t):
    r = run(t)
    retry = r["status"] == "CHECK_ERROR"
    if retry:
        r = run(t)
    return dict(key=t.key, fingerprint=fingerprint(t), baseline=r["status"],
                seed=r.get("selected"), eligible=eligible(r), retry=retry)


def real_exit(t, model, inputs):
    fn = parse(t.source)
    args = [inputs[str(x)] for x in model.inputs]
    trace = []
    result = execute(fn, *args, max_iterations=8, trace=lambda _, i, env: trace.append(env))
    values = {str(x): trace[-1][str(x)] for x in model.state}
    if (result != _native(t.source, fn.name, args)
            or not z3.is_true(at(z3.And(model.pre, model.invariant, z3.Not(model.guard),
                                       model.post), {**inputs, **values}))):
        raise ValueError("unconfirmed reachable exit")
    return dict(inputs=inputs, exit=values)


def find(t, model, exclude=None):
    """Search actual prefixes. For the pair only, require a second bad exit."""
    current = model.init
    path = model.pre
    bad = z3.And(model.invariant, z3.Not(model.guard), z3.Not(model.post))
    if exclude is not None:
        path = z3.And(path, z3.Or(*[x != exclude[str(x)] for x in model.inputs]))
    for depth in range(9):
        def subst(expr):
            return z3.substitute(expr, *zip(model.state, current))

        guard = subst(model.guard)
        goal = z3.And(path, z3.Not(guard), subst(model.post),
                      bad if exclude is None else True)
        if depth:
            check = query(goal, 800)
            if check.status == "sat":
                inputs = {str(x): check.assignment.get(str(x), 0) for x in model.inputs}
                real = real_exit(t, model, inputs)
                if real["exit"] != state(model, current, inputs):
                    raise ValueError("trace mismatch")
                if exclude is not None:
                    return real
                fake = state(model, model.state, check.assignment)
                if not z3.is_true(at(bad, {**inputs, **fake})):
                    raise ValueError("unconfirmed bad exit")
                return real, dict(inputs=inputs, exit=fake)
        path = z3.And(path, guard)
        current = tuple(z3.simplify(subst(x)) for x in model.step)


def prompt(t, seed, evidence, mode):
    return ("Propose one complete inductive loop invariant. Return JSON only "
            '{"condition":"..."}. Use loop-head variables and old_ arguments. '
            "Python integer comparisons, and/or/not, +, -, constant multiplication, "
            "// and % by positive literals only. No calls, if-expressions or chained "
            "comparisons. The rank is fixed. The local invariant is inductive but "
            "permits this incorrect exit, which need not be reachable.\n" +
            t.source + "\n" + t.spec + "\n" +
            json.dumps(dict(invariant=seed["invariant"], rank=seed["rank"],
                            bad=evidence["bad"]), sort_keys=True) +
            ("" if mode == "single" else "\nVerified reachable correct exit: " +
             json.dumps(evidence[mode], sort_keys=True)))


def evaluate(t, row, index, key=None):
    if row["key"] != t.key or row["fingerprint"] != fingerprint(t):
        raise ValueError("case changed")
    if not row["eligible"]:
        return row
    seed = row["seed"]
    fn = parse(t.source)
    model = attempt(fn, t.spec, seed["invariant"], seed["rank"], 1000).model
    verified = judge(model)
    if (not eligible(dict(status=row["baseline"], selected=seed))
            or verified["status"] != "UNKNOWN" or verified["checks"] != seed["checks"]):
        raise ValueError("seed no longer eligible")
    if "evidence" not in row:
        pair = find(t, model)
        if not pair:
            return dict(row, missing="pair")
        good, bad = pair
        control = find(t, model, good["inputs"])
        if not control:
            return dict(row, missing="control")
        row["evidence"] = dict(pair=good, bad=bad, control=control)
    ev = row["evidence"]
    for name in ("pair", "control"):
        if real_exit(t, model, ev[name]["inputs"]) != ev[name]:
            raise ValueError("reachable exit mismatch")
    bad = ev["bad"]
    if (any(set(e["inputs"]) != set(map(str, model.inputs)) for e in ev.values())
            or ev["pair"]["inputs"] != bad["inputs"] or ev["control"]["inputs"] == bad["inputs"]
            or set(bad["exit"]) != set(map(str, model.state))
            or not z3.is_true(at(z3.And(model.pre, model.invariant, z3.Not(model.guard),
                                        z3.Not(model.post)), {**bad["inputs"], **bad["exit"]}))):
        raise ValueError("bad collision")
    floor, offsets = strengthenings(model)
    row["symbolic"] = judge(replace(model, invariant=z3.And(model.invariant, floor, *offsets)))
    if key is None and "answers" not in row:
        return row
    order = MODES[index % 3:] + MODES[:index % 3]
    row["scores"] = {}
    for mode in order:
        text = prompt(t, seed, ev, mode)
        if key is not None:
            row.setdefault("answers", {})[mode] = ask(text, key)
        answer = row["answers"][mode]
        if hashlib.sha256(text.encode()).hexdigest() != answer["prompt_hash"]:
            raise ValueError("prompt drift")
        try:
            extra = expand(answer["condition"])
            proposal = attempt(fn, t.spec, extra, seed["rank"], 1000).model
        except (KeyError, ValueError, SyntaxError, RecursionError, z3.Z3Exception):
            row["scores"][mode] = {"error": answer.get("error", "INVALID")}
            continue
        merged = replace(model, invariant=z3.And(model.invariant, proposal.invariant))
        row["scores"][mode] = dict(alone=judge(proposal), merged=judge(merged))
    return row


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path)
    parser.add_argument("--deepseek", action="store_true")
    args = parser.parse_args()
    rows = ([json.loads(s) for s in args.input.read_text(encoding="utf-8-sig").splitlines()]
            if args.input else [screen(t) for t in cases()])
    if args.deepseek:
        from proof_forge.provider import configured_key
        key = configured_key()
        if not key:
            parser.error("missing provider key")
    else:
        key = None
    for i, (task, row) in enumerate(zip(cases(), rows, strict=True)):
        print(json.dumps(evaluate(task, row, i, key), ensure_ascii=False), flush=True)
