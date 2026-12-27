"""Fixed v3.21 suite with only 704's specification added, plus separate controls."""
from dataclasses import replace
import json

from experiments.leetcode_review import audit
from experiments.leetcode_suite import EX, Task
from experiments.stream_review import programs as previous


def example(name):
    return tuple((EX / (name+"."+ext)).read_text(encoding="utf8") for ext in ("py", "toml"))


BINARY, EQUAL = example("binary_search")
INSERT, LOWER = example("insert_position")
HOURS, TARGET = example("met_target")
UPPER = LOWER.replace("lower", "upper")
FILTER = """def in_window(xs, start, stop, minimum):
    hits = 0
    for i, x in enumerate(xs):
        if start <= i and i < stop and x >= minimum:
            hits += 1
    return hits
"""
WINDOW = '[count_match]\nwhen = "index >= start and index < stop and value >= minimum"'


def programs():
    for task in previous():
        if task.number == "704":
            assert task.source == BINARY
            yield replace(task, spec=EQUAL, gap="")
        else:
            yield task


def controls():
    for label, source, spec in [
        ("35", INSERT, LOWER),
        ("upper", INSERT.replace("target >", "target >="), UPPER),
        ("2798", HOURS, TARGET),
        ("window", FILTER, WINDOW),
        ("last_excluded", FILTER.replace("i < stop", "i <= stop"), WINDOW),
        ("strict_threshold", HOURS.replace(">=", ">"), TARGET),
        ("skip_tie", INSERT.replace("target >", "target >="), LOWER),
        ("bad_return", BINARY.replace("return lo", "return lo + 1"), EQUAL),
        ("stalled", BINARY.replace("mid + 1", "mid"), EQUAL),
        ("unguarded", BINARY.replace("lo < len(nums) and ", ""), EQUAL),
    ]:
        yield Task(label, "interval_controls", "parameter", source, spec, variant="extra")


if __name__ == "__main__":
    for t in (*programs(), *controls()):
        print(json.dumps(audit(t), ensure_ascii=False), flush=True)
