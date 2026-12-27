"""Keep all fixed programs unchanged. Supply a contract for 560 only."""
from dataclasses import replace
import json

from experiments.interval_review import example, programs as previous
from experiments.leetcode_suite import Task
from experiments.v4_review import evaluate

SOURCE, SPEC = example("subarray_sum")


def programs():
    for t in previous():
        if t.number == "560":
            if t.source != SOURCE or t.spec is not None:
                raise ValueError("fixed program drift")
            yield replace(t, spec=SPEC, gap="")
        else:
            yield t


def controls():
    for stream in ("value", "prefix_sum"):
        for match in ("equal", "sum", "difference"):
            prefix = stream == "prefix_sum"
            args = "xs" if match == "equal" else "xs, target"
            lookup = dict(equal="key", sum="target - key", difference="key - target")[match]
            start = "{0: 1}" if prefix else "{}"
            setup = "    running = 0\n" if prefix else ""
            calc = "running = running + item\n        key = running" if prefix else "key = item"
            src = f"""def count({args}):
    freq = {start}
    pairs = 0
{setup}    for item in xs:
        {calc}
        hits = freq.get({lookup}, 0)
        freq[key] = 1 + freq.get(key, 0)
        pairs = hits + pairs
    return pairs
"""
            spec = f'[pairs]\nstream="{stream}"\nmatch="{match}"\n'
            task = Task(stream+"_"+match, "control", "pairs", src, spec)
            yield task
            yield replace(task, source=src.replace("1 + freq.get(key, 0)", "1"), variant="bug")


if __name__ == "__main__":
    for group, tasks in [("fixed", programs()), ("control", controls())]:
        for task in tasks:
            print(json.dumps(evaluate(task, group)), flush=True)
