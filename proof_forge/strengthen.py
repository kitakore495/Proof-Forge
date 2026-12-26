"""Strengthen an inductive invariant without changing its rank or contract."""
import argparse
import json
from itertools import islice
from pathlib import Path

from .frontend import parse
from .synthesis import attempt, balances, contract_only, templates
from .symbolic import read_spec


def eligible(report):
    expected = {"init": "unsat", "preserve": "unsat", "exit": "sat",
                "lower_bound": "unsat", "decrease": "unsat"}
    return (report.domain.status == "sat" and
            {k: v.status for k, v in report.checks.items()} == expected)


def initial(fn, spec, ms=5000):
    proof = read_spec(spec, True)["proof"]
    return attempt(fn, contract_only(spec), proof["invariant"], proof["rank"], ms)


def extend(fn, spec, clause, ms=5000):
    seed = initial(fn, spec, ms)
    if not eligible(seed.report):
        raise ValueError("要求仅退出义务失败且其他四项已证")
    if not isinstance(clause, str) or not 0 < len(clause.strip()) <= 2048:
        raise ValueError("需要非空的短布尔表达式")
    # Parse the proposed expression independently, then use newlines to delimit comments.
    from .symbolic import formula
    env = {s.decl().name(): s for s in seed.model.inputs + seed.model.state}
    formula({"invariant": clause}, "invariant", env)
    combined = f"({seed.invariant.strip()}\n) and ({clause.strip()}\n)"
    return attempt(fn, contract_only(spec), combined, seed.rank, ms)


def template_repair(fn, spec, ms=5000):
    seed = initial(fn, spec, ms)
    if not eligible(seed.report):
        raise ValueError("初始证明不适用")
    model = seed.model
    names = tuple(s.decl().name() for s in model.state)
    old = tuple(s.decl().name() for s in model.inputs)
    clauses = list(islice(balances(fn, model), 32))
    clauses.extend(islice(templates(names, old), 64 - len(clauses)))
    # One extra predicate per trial. Each candidate gets a fresh full verification.
    unknown = False
    for i, clause in enumerate(clauses, 1):
        trial = extend(fn, spec, clause, ms)
        if trial.report.verdict == "PROVED":
            return dict(status="PASS", tried=i, clause=clause)
        unknown |= (trial.report.domain.status != "sat" or
                    any(c.status not in ("sat", "unsat") for c in trial.report.checks.values()))
    return dict(status="INCONCLUSIVE" if unknown else "FAIL", tried=len(clauses))


if __name__ == "__main__":
    import sys
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser()
    parser.add_argument("program", type=Path)
    parser.add_argument("spec", type=Path)
    parser.add_argument("--add")
    parser.add_argument("--save", type=Path)
    args = parser.parse_args()
    try:
        fn = parse(args.program.read_text(encoding="utf8"))
        spec = args.spec.read_text(encoding="utf8")
        seed = initial(fn, spec)
        if not eligible(seed.report):
            parser.error("requires an exit-only failure")
        print("退出反模型（未确认可达）", json.dumps(seed.report.checks["exit"].assignment))
        if args.add is None:
            if args.save:
                parser.error("--save requires --add")
        else:
            result = extend(fn, spec, args.add)
            print(result.report.verdict, {k: c.status for k, c in result.report.checks.items()})
            if result.report.verdict != "PROVED":
                raise SystemExit(1)
            if args.save:
                with args.save.open("x", encoding="utf8") as out:
                    out.write(result.text)
    except (ValueError, OSError, RecursionError) as exc:
        parser.error(str(exc))
