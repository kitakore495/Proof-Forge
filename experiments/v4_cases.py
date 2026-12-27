"""Development cases for v4, including a separate new set and broken controls."""
from dataclasses import replace
from experiments.leetcode_suite import EX, Task
from experiments.transfer_cases import case


def examples():
    for name in ("odd_interval", "delivery_batches", "digital_root"):
        yield Task(name, "development", "integer", (EX / (name+".py")).read_text(),
                   (EX / (name+".toml")).read_text())


def fresh():
    yield case("credit_packs", "resource", """def credit_packs(n):
    sent = 0
    while n >= 11:
        n -= 8
        sent += 8
    return sent
""", "old_n >= 3", "result == 8 * ((old_n - 3) // 8)")
    yield case("skip", "stride", """def skip(start, stop):
    p = start
    count = 0
    while p < stop:
        count += 1
        p += 5
    return count
""", "old_stop >= old_start", "result == (old_stop - old_start + 4) // 5")
    yield case("shrink", "converging", """def shrink(a, b):
    while a < b:
        a += 2
        b -= 3
    return a
""", "old_a <= old_b", "result == old_a + 2 * ((old_b - old_a + 4) // 5)")
    yield case("queue", "delay", """def queue(n):
    now = 0
    last = 0
    while n > 0:
        last = now
        now += 3
        n -= 1
    return last
""", "old_n >= 1", "result == 3 * (old_n - 1)")
    yield case("phase", "periodic", """def phase(n):
    code = 2
    while n > 0:
        code = (code + 3) % 8
        n -= 1
    return code
""", "old_n >= 0", "result == (old_n * 3 + 2) % 8")
    yield case("capped", "threshold", """def capped(n, limit):
    total = 0
    while n > 0:
        if total < limit:
            total += 2
        n -= 1
    return total
""", "old_n >= 0 and old_limit >= 0",
               "(2 * old_n < old_limit and result == 2 * old_n) or "
               "(2 * old_n >= old_limit and result == 2 * ((old_limit + 1) // 2))")


def bugs():
    edits = [("low += 2", "low += 3"), (">= 6", "> 6"), (">= 10", "> 10"),
             ("sent += 8", "sent += 7"), ("p < stop", "p <= stop"),
             ("b -= 3", "b -= 2"), ("now += 3", "now += 2"), ("% 8", "% 7"),
             ("total < limit", "total <= limit")]
    for task, (a, b) in zip([*examples(), *fresh()], edits, strict=True):
        assert a in task.source
        yield replace(task, source=task.source.replace(a, b), variant="bug")
