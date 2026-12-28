"""Separate fixed regression, development programs, and intentional mutations."""
from dataclasses import replace
import json

from experiments.interval_review import example
from experiments.leetcode_suite import Task
from experiments.pair_review import programs as previous
from experiments.v4_review import evaluate

CASES = {
    "all_distinct": ("AtCoder ABC154 C", "uniqueness"),
    "gap_exists": ("AtCoder ABC296 C", "symmetric_gap"),
    "recent_event": ("events", "near"),
    "spaced_event": ("events", "far"),
    "drift": ("telemetry", "affine"),
    "slot_collision": ("allocation", "residue"),
}


def fixed():
    src, spec = example("find_pair")
    for t in previous():
        if t.number == "1":
            if t.source != src or t.spec is not None:
                raise ValueError("fixed program drift")
            yield replace(t, spec=spec, gap="")
        else:
            yield t


def development():
    for name, (origin, family) in CASES.items():
        yield Task(name, origin, family, *example(name))


def mutations():
    for name, old, new in [
        ("find_pair", "target - x", "target + x"),
        ("find_pair", "], i]", "], i+1]"),
        ("find_pair", "seen[x] = i", "seen[x] = i - 1"),
        ("recent_event", "<=", "<"),
        ("recent_event", "last[code] = tick", "if code not in last:\n            last[code] = tick"),
        ("spaced_event", "if code not in first:\n            ", ""),
        ("gap_exists", "delta == 0 or ", ""),
        ("gap_exists", "value + delta in seen or ", ""),
        ("all_distinct", "if x in known", "if x + 1 in known"),
        ("slot_collision", "% 16", "% 15"),
        ("drift", "reading - t", "reading + t"),
    ]:
        src, spec = example(name)
        if old not in src:
            raise ValueError("mutation drift")
        yield Task(name, "mutation", old, src.replace(old, new), spec, variant="bug")


if __name__ == "__main__":
    for group, tasks in [("fixed", fixed()), ("development", development()), ("mutation", mutations())]:
        for num, task in enumerate(tasks):
            row = evaluate(task, group)
            row.update(case=num, family=task.family, origin=task.group)
            print(json.dumps(row), flush=True)
