"""Post-hoc existence checks, separate from both automatic and LLM scores."""
import json

from experiments.leetcode_review import digest, run
from experiments.leetcode_suite import controls, tasks

WITNESSES = {
    "1523/primary": dict(
        invariant="high == old_high and low == 2 * (old_low // 2) + 1 + 2 * count "
                  "and low <= high + 2",
        rank="high - low"),
    "2739/expanded": dict(
        invariant="main >= 0 and spare >= 0 and spare <= old_spare "
                  "and 10 * (main + spare) + distance == 10 * (old_main + old_spare) "
                  "and ((spare > 0 and main >= 1 and main == old_main - 4 * (old_spare - spare)) "
                  "or (spare == 0 and old_main >= 4 * old_spare + 1))",
        rank="main"),
}


def check():
    for t in (*tasks(), *controls()):
        if t.key in WITNESSES:
            candidate = WITNESSES[t.key]
            yield dict(key=t.key, digest=digest(t), candidate=candidate, result=run(t, candidate))


if __name__ == "__main__":
    for row in check():
        print(json.dumps(row, ensure_ascii=False))
