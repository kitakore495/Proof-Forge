"""Frozen single-shot pilot. Each task scores once, never once per VC."""
import argparse
import json
from pathlib import Path

from .paired import capture, contracts, replay
from proof_forge.crosscheck import compare
from proof_forge.frontend import parse

TASKS = {
    "toggle": ("""def toggle(n):
    bit = 0
    while n > 0:
        bit = 1 - bit
        n -= 1
    return bit
""", "old_n >= 0", "result == old_n % 2",
               "0 <= result and result < 2 and (old_n - result) % 2 == 0"),
    "distance": ("""def distance(x):
    steps = 0
    while x != 0:
        if x < 0:
            x += 1
        else:
            x -= 1
        steps += 1
    return steps
""", "old_x >= -100", "(old_x >= 0 and result == old_x) or (old_x < 0 and result == -old_x)",
                 "result >= 0 and (result == old_x or result == -old_x)"),
    "drain": ("""def drain(n):
    while n > 0:
        n -= 1
    return n
""", "old_n >= 0", "result == 0", "result <= 0 and result >= 0"),
    "bundle": ("""def bundle(n):
    boxes = 0
    while n >= 7:
        n -= 7
        boxes += 1
    return boxes
""", "old_n >= 0", "result == old_n // 7",
               "7 * result <= old_n and old_n < 7 * (result + 1)"),
    "split": ("""def split(n):
    a = 0
    b = 0
    while n > 0:
        if a == b:
            a += 1
        else:
            b += 1
        n -= 1
    return a - b
""", "old_n >= 0", "result == old_n % 2",
              "result == old_n - 2 * (old_n // 2)"),
    "catchup": ("""def catchup(a, b):
    ticks = 0
    while a < b:
        a += 3
        b += 1
        ticks += 1
    return ticks
""", "old_a <= old_b", "result == (old_b - old_a + 1) // 2",
                "2 * result >= old_b - old_a and 2 * result < old_b - old_a + 2"),
}
ARMS = ("base", "lift", "recover", "balance")


def score(statuses):
    # A symbolic win requires one method succeeding on BOTH sides.
    if "CONFLICT" in statuses.values():
        raise ValueError("inconsistent verification results")
    if statuses["model"] not in ("BOTH_TRANSFER", "HINT_GAP", "NEITHER_PROVES"):
        return "UNRESOLVED"
    symbolic = any(statuses[m] == "BOTH_TRANSFER" for m in ARMS)
    if not symbolic and any(statuses[m] not in ("HINT_GAP", "NEITHER_PROVES") for m in ARMS):
        return "UNRESOLVED"
    return {(True, True): "BOTH", (False, True): "MODEL_ONLY",
            (True, False): "SYMBOLIC_ONLY", (False, False): "NEITHER"}[
                symbolic, statuses["model"] == "BOTH_TRANSFER"]


def evaluate(path):
    records = {}
    for line in path.read_text(encoding="utf8").splitlines():
        row = json.loads(line)
        key = row["case"], row["side"]
        if key in records or key[0] not in TASKS or key[1] not in ("A", "B"):
            raise ValueError("duplicate or extraneous sample")
        records[key] = row
    for name, task in TASKS.items():
        fn = parse(task[0])
        arms = {m: compare(fn, *contracts(task), mode=m) for m in ARMS}
        arms["model"] = replay(name, task, records)
        statuses = {m: data["status"] for m, data in arms.items()}
        yield dict(case=name, category=score(statuses), statuses=statuses, arms=arms)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--capture", type=Path, help="12 paid DeepSeek calls")
    group.add_argument("--replay", type=Path)
    args = parser.parse_args()
    if args.capture:
        capture(args.capture, TASKS)
    else:
        for result in evaluate(args.replay):
            print(json.dumps(result))
