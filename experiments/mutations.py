"""Offline mutation audit. Only the fixed, reviewed fixtures are executed."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
from time import perf_counter

from .mutation_cases import BOUND, BUDGET_MS, DOMAIN, suites, variants
from proof_forge.check_cli import bounded
from proof_forge.counterexample import find, replay
from proof_forge.frontend import parse
from proof_forge.ir import While
from proof_forge.symbolic import build


def reference(name, src, contract, oracle):
    # Private fixture source only. No command-line source or expressions accepted.
    scope = {"__builtins__": {}}
    exec(compile(src, "<fixture>", "exec"), scope)
    fn = scope[name]
    target = compile(contract.split('ensures = "')[1].split('"')[0], "<goal>", "eval")
    wrong = {}
    for n in DOMAIN:
        expected = oracle(n)
        if not eval(target, scope, {"old_n": n, "result": expected}):
            raise ValueError("oracle disagrees with contract")
        actual = fn(n)
        if actual != expected:
            wrong[n] = (actual, expected)
    return fn, wrong


def sample(fn, oracle, inputs):
    start = perf_counter()
    for i, n in enumerate(inputs, 1):
        if (perf_counter() - start) * 1000 >= BUDGET_MS:
            return dict(status="TIMEOUT", tested=i - 1)
        actual = fn(n)
        if actual != oracle(n):
            return dict(status="DISPROVED", tested=i, input=n, actual=actual, expected=oracle(n))
    return dict(status="NO_HIT", tested=len(inputs))


def symbolic(src, spec):
    fn = parse(src)
    if any(isinstance(s, While) for s in fn.body):
        spec += '\n[proof]\ninvariant = "0 == 0"\nrank = "0"\n'
    model = build(fn, spec)
    result = find(model, fn.params, BOUND, BUDGET_MS)
    if result.status == "CANDIDATE":
        result = replay(src, spec, result.inputs, BOUND, depth=result.depth)
        if result.status != "VIOLATION":
            raise ValueError("symbolic witness failed replay")
        return dict(status="DISPROVED", evidence=asdict(result))
    return dict(status=result.status, depth=result.depth)


def timed(func, *args):
    start = perf_counter()
    data = func(*args)
    elapsed = (perf_counter() - start) * 1000
    if elapsed > BUDGET_MS:
        data = dict(status="TIMEOUT", late_status=data["status"])
    return dict(data, ms=round(elapsed, 3))


def validate(methods, wrong):
    for method, result in methods.items():
        if result["status"] == "PROVED" and wrong:
            raise AssertionError(f"false proof by {method}: n={min(wrong)}")
        if result["status"] == "DISPROVED":
            if method in ("bmc", "check"):
                ev = result["evidence"]
                if ev["status"] != "VIOLATION":
                    raise AssertionError("missing replay")
                n, = ev["inputs"]
            else:
                ev, n = result, result["input"]
            if wrong.get(n) != (ev["actual"], ev["expected"]):
                raise AssertionError(f"false counterexample by {method}")


def evaluate():
    for family, edit, src, spec, oracle, anchors in variants():
        fn, wrong = reference(family, src, spec, oracle)
        if edit == "control" and wrong:
            raise AssertionError(f"{family} control failed")
        methods = {key: timed(sample, fn, oracle, inputs)
                   for key, inputs in suites(anchors).items()}
        methods["bmc"] = timed(symbolic, src, spec)
        job = dict(source=src, spec=spec, bound=BOUND, budget_ms=BUDGET_MS,
                   candidates=None, deepseek=False)
        methods["check"] = timed(bounded, job)
        validate(methods, wrong)
        yield dict(case=family + "_" + edit, family=family, edit=edit,
                   kind="control" if edit == "control" else "bug" if wrong else "equivalent",
                   bad_inputs=len(wrong), first_bad=min(wrong, default=None), methods=methods)


def summarize(rows):
    bugs = [r for r in rows if r["kind"] == "bug"]
    escaped = [r for r in bugs if r["methods"]["smoke"]["status"] == "NO_HIT"]
    def hits(group, key):
        return [r["case"] for r in group if r["methods"][key]["status"] == "DISPROVED"]
    keys = ("smoke", "random64", "boundary64", "bmc", "check")
    return dict(controls=sum(r["kind"] == "control" for r in rows),
                equivalent=[r["case"] for r in rows if r["kind"] == "equivalent"],
                bugs=len(bugs), missed_by_smoke=[r["case"] for r in escaped],
                detected={k: len(hits(bugs, k)) for k in keys},
                detected_after_smoke={k: hits(escaped, k) for k in keys[1:]},
                check_misses=[r["case"] for r in bugs if r["case"] not in hits(bugs, "check")])


def export(name, directory):
    for family, edit, src, spec, _, _ in variants():
        if name == family + "_" + edit:
            directory.mkdir()
            (directory / "case.py").write_text(src, encoding="utf8")
            (directory / "case.toml").write_text(spec, encoding="utf8")
            return
    raise ValueError("unknown case")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--export", nargs=2, metavar=("CASE", "NEW_DIRECTORY"))
    parser.add_argument("--details", type=Path)
    args = parser.parse_args()
    if args.export:
        export(args.export[0], Path(args.export[1]))
    else:
        rows = list(evaluate())
        if args.details:
            with args.details.open("x", encoding="utf8") as out:
                json.dump(rows, out, ensure_ascii=False, indent=2)
        print(json.dumps(summarize(rows), indent=2))
