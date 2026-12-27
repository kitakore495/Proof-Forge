"""Development comparisons. Different sources, identical specifications."""
from dataclasses import replace
import json

from experiments.branch_cases import cases
from experiments.leetcode_review import audit


def controls():
    larger, _, _, counts, flags = cases()
    yield replace(larger, variant="wrong_order", source=larger.source.replace(">=", "<"))
    yield replace(counts, variant="zero", source=counts.source.replace("z != 0", "z > 1"))
    yield replace(flags, variant="toggle", source=flags.source.replace("1 - parity", "1"))


if __name__ == "__main__":
    for task in (*cases(), *controls()):
        print(json.dumps(audit(task)), flush=True)
