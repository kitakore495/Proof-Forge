"""Replay the v3.21 programs. Change only the four missing sequence goals."""
from dataclasses import replace
import hashlib
import json

from experiments.leetcode_review import audit
from experiments.leetcode_suite import tasks

GOALS = {
    "1732": "high(max(0, prefix_sum(value)))",
    "485": "high(streak(value == 1))",
    "2016": "high(value - low(value) if value > low(value) else -1)",
    "1749": "high(max(suffix(value), suffix(-value)))",
}


def spec(goal):
    return "[sequence]\ncompose = " + json.dumps(goal) + "\n"


def programs():
    for t in tasks():
        if t.number in GOALS:
            yield replace(t, spec=spec(GOALS[t.number]), gap="")
        else:
            yield t


def errors():
    changes = {"1732": ("return top", "return height"),
               "485": ("run += 1", "run += 2"),
               "2016": ("best = -1", "best = 0"),
               "1749": ("max(best, -down)", "max(best, down)")}
    for t in programs():
        if t.number in changes:
            old, new = changes[t.number]
            assert old in t.source
            yield replace(t, variant="bug", source=t.source.replace(old, new))


def alternatives():
    t = next(t for t in programs() if t.number == "1749")
    # Same objective via the range of all prefix sums, including zero.
    expr = "max(0, high(prefix_sum(value))) - min(0, low(prefix_sum(value)))"
    yield replace(t, variant="range_goal", spec=spec(expr))
    yield replace(t, variant="range_program", spec=spec(expr), source="""def amplitude(data):
    total = 0
    bottom = 0
    top = 0
    for x in data:
        total += x
        bottom = min(bottom, total)
        top = max(top, total)
    return top - bottom
""")


if __name__ == "__main__":
    for task in (*programs(), *errors(), *alternatives()):
        digest = hashlib.sha256(task.source.encode()).hexdigest()
        print(json.dumps(dict(source_hash=digest, **audit(task)), ensure_ascii=False), flush=True)
