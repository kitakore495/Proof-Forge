"""Post-hoc checks. No online requests. Never used by regular verification."""
import ast
from copy import deepcopy
import json

import z3

from experiments.hidden_review import ANSWERS, batches, jobs, read, verify, digest
from proof_forge.frontend import integer
from proof_forge.sequence import analyze_scan
from proof_forge.symbolic import term


def subtrees(src, names, item):
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, (ast.Name, ast.BinOp, ast.UnaryOp)):
            used = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
            if used and used <= set(names) | {item}:
                yield node, item in used


def zero_inputs(src, names, item):
    for node, depends in subtrees(src, names, item):
        if not depends:
            continue
        expr = ast.Expression(deepcopy(node))
        for parent in ast.walk(expr):
            for field, child in ast.iter_fields(parent):
                if isinstance(child, ast.Name) and child.id == item:
                    setattr(parent, field, ast.Constant(0))
        if any(isinstance(n, ast.Name) for n in ast.walk(expr)):
            yield ast.unparse(expr)


def compare_values(src, names, item, atom):
    # Equivalent as integer functions on arbitrary states? The loop element
    # is independent. Exclude conditional assumptions from this comparison.
    env = {n: z3.Int(n) for n in [*names, item]}
    def translate(node):
        return term(integer(node, set(env)), env)
    expr = translate(ast.parse(atom, mode="eval").body)
    unknown = False
    for node, _ in subtrees(src, names, item):
        solver = z3.Solver()
        solver.set(timeout=500)
        solver.add(expr != translate(node))
        result = solver.check()
        if result == z3.unsat:
            return dict(status="equal", example=ast.unparse(node))
        unknown |= result == z3.unknown
    return dict(status="inconclusive" if unknown else "distinct")


def audit(job, answer):
    key, arm, text, src, spec, names, _ = job
    if (key, arm, digest(text)) != (answer["name"], answer["arm"], answer["prompt_hash"]):
        raise ValueError("archive mismatch")
    obj = answer["answer"]
    out = dict(name=key, arm=arm)
    if arm == "direct":
        final = analyze_scan(src, spec, 0, candidates=json.dumps(obj))["steps"][-1]
        return dict(out, checks=final.get("checks", final["status"]))
    item = next(n.target.id for n in ast.walk(ast.parse(src)) if isinstance(n, ast.For))
    out["neutral"] = []
    for group in batches(zero_inputs(src, names, item)):
        test = verify(src, spec, {"features": group})
        out["neutral"].append(dict(inputs=group, result=test))
        if test["status"] == "PROVED":
            break
    full = verify(src, spec, obj)
    if full["status"] == "PROVED":
        keep = full["search"]["atoms"].copy()
        for atom in keep.copy():
            trial = [x for x in keep if x != atom]
            if trial and verify(src, spec, {"features": trial})["status"] == "PROVED":
                keep = trial
        out["retained"] = {x: compare_values(src, names, item, x) for x in keep}
        out["proof"] = verify(src, spec, {"features": keep})
    return out


if __name__ == "__main__":
    for job, answer in zip(jobs(), read(ANSWERS), strict=True):
        print(json.dumps(audit(job, answer)), flush=True)
