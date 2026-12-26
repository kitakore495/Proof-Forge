"""Exploratory constant-step repair, separate from the frozen exit study."""
import argparse
from pathlib import Path

import z3

from .frontend import parse
from .strengthen import eligible, extend, initial


def candidates(seed):
    """If x' - x is a constant d, x - entry(x) stays divisible by |d|."""
    if not eligible(seed.report):
        raise ValueError("expected an exit-only failure")
    model = seed.model
    values = seed.report.checks["exit"].assignment
    for x, start, step in zip(model.state, model.init, model.step, strict=True):
        start = z3.simplify(start)
        delta = z3.simplify(step - x)
        if not z3.is_int_value(delta):
            continue
        d = abs(delta.as_long())
        if d == 1:
            continue
        name = x.decl().name()
        if z3.is_int_value(start):
            entry, value = str(start.as_long()), start.as_long()
        elif any(start.eq(i) for i in model.inputs):
            entry = start.decl().name()
            value = values.get(entry)
        else:
            continue
        # A new clause true on the old refuting state cannot repair it alone.
        if name in values and value is not None:
            diff = values[name] - value
            if (diff if d == 0 else diff % d) == 0:
                continue
        if d == 0:
            yield f"{name} == {entry}"
        else:
            yield f"({name} - ({entry})) % {d} == 0"


def repair(fn, spec, ms=5000):
    seed = initial(fn, spec, ms)
    for clause in candidates(seed):
        trial = extend(fn, spec, clause, ms)
        if trial.report.verdict == "PROVED":
            return clause, trial
    return None, None


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("program", type=Path)
    parser.add_argument("spec", type=Path)
    parser.add_argument("--save", type=Path)
    args = parser.parse_args()
    try:
        fn = parse(args.program.read_text(encoding="utf8"))
        clause, trial = repair(fn, args.spec.read_text(encoding="utf8"))
        if trial is None:
            print("UNKNOWN")
            raise SystemExit(1)
        if args.save:
            with args.save.open("x", encoding="utf8") as out:
                out.write(trial.text)
        print("PROVED", clause)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
