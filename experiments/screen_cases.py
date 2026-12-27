"""New development programs for the fixed-pool comparison."""
from experiments.transfer_cases import case

POOL = 32
BUDGET = 8


def cases():
    yield case("batches", "rounding", """def batches(n):
    delivered = 0
    while n >= 6:
        delivered += 4
        n -= 4
    return delivered
""", "old_n >= 2", "result == 4 * ((old_n - 2) // 4)")
    yield case("until", "converging", """def until(n):
    i = 0
    j = n
    while i + 1 < j:
        i += 1
        j -= 2
    return i
""", "old_n >= 1", "result == (old_n + 1) // 3")
    yield case("pack", "carry", """def pack(n):
    spare = 0
    boxes = 0
    while n > 0:
        spare += 2
        if spare >= 5:
            spare -= 5
            boxes += 1
        n -= 1
    return boxes
""", "old_n >= 0", "result == (old_n * 2) // 5")
    yield case("clamp", "threshold", """def clamp(n, cap):
    level = 0
    while n > 0:
        if level < cap:
            level += 1
        n -= 1
    return level
""", "old_n >= 0 and old_cap >= 0",
               "(old_n < old_cap and result == old_n) or (old_n >= old_cap and result == old_cap)")
    yield case("cooldown", "delay", """def cooldown(n):
    pending = 3
    done = 0
    while n > 0:
        if pending > 0:
            pending -= 1
        else:
            done += 1
        n -= 1
    return done
""", "old_n >= 3", "result == old_n - 3")
    yield case("swing", "parity", """def swing(n):
    s = 1
    while n > 0:
        s = -s
        n -= 1
    return s
""", "old_n >= 0", "result == 1 - 2 * (old_n % 2)")
