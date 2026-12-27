"""Frozen pilot extension. Variants of prior families, not unobserved families."""
from experiments.transfer_cases import case

LIMIT = 8


def cases():
    yield case("reserve", "resource", """def reserve(n):
    count = 0
    while n >= 7:
        count += 1
        n -= 5
    return count
""", "old_n >= 2", "result == (old_n - 2) // 5")
    yield case("chase", "converging", """def chase(n):
    front = 0
    while n > front:
        n -= 1
        front += 3
    return front
""", "old_n >= 0", "result == 3 * ((old_n + 3) // 4)")
    yield case("credit", "threshold", """def credit(n, quota):
    saved = 0
    while n > 0:
        if quota > 0:
            saved += 1
            quota -= 1
        n -= 1
    return saved
""", "old_n >= 0 and old_quota >= 0",
               "(old_n <= old_quota and result == old_n) or (old_n > old_quota and result == old_quota)")
    yield case("reset", "periodic", """def reset(n):
    v = 0
    while n > 0:
        if v == 3:
            v = -2
        else:
            v += 1
        n -= 1
    return v
""", "old_n >= 0", "result == (old_n + 2) % 6 - 2")
    yield case("shift", "delay", """def shift(n):
    p = 0
    q = 0
    r = 0
    while n > 0:
        r = q
        q = p
        p += 1
        n -= 1
    return r
""", "old_n >= 2", "result == old_n - 2")
    yield case("every", "periodic", """def every(n):
    taken = 0
    while n > 0:
        if n % 4 == 1:
            taken += 1
        n -= 1
    return taken
""", "old_n >= 0", "result == (old_n + 3) // 4")
