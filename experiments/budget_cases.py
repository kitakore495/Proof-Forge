"""Frozen development set. Candidates cannot change the rank or contracts."""
from experiments.transfer_cases import case

LIMIT = 8


def cases():
    yield case("tickets", "batch", """def tickets(n):
    used = 0
    while n > 0:
        n -= 4
        used += 1
    return used
""", "old_n >= 0", "result == (old_n + 3) // 4")
    yield case("gate", "threshold", """def gate(n, k):
    count = 0
    while n > 0:
        if n > k:
            count += 1
        n -= 1
    return count
""", "old_n >= 0 and old_k >= 0",
               "(old_n <= old_k and result == 0) or (old_n > old_k and result == old_n - old_k)")
    yield case("exchange", "resource", """def exchange(n):
    earned = 0
    while n >= 5:
        n -= 5
        earned += 1
        n += 2
    return earned
""", "old_n >= 2", "result == (old_n - 2) // 3")
    yield case("stripe", "periodic", """def stripe(n):
    s = 0
    while n > 0:
        if n % 3 == 0:
            s += 2
        else:
            s -= 1
        n -= 1
    return s
""", "old_n >= 0", "result == -(old_n % 3)")
    yield case("lag", "delay", """def lag(n):
    a = 0
    b = 0
    while n > 0:
        b = a
        a += 1
        n -= 1
    return b
""", "old_n >= 1", "result == old_n - 1")
    yield case("wrap", "phase", """def wrap(n):
    p = 1
    while n > 0:
        p += 3
        if p >= 7:
            p -= 7
        n -= 1
    return p
""", "old_n >= 0", "result == (1 + 3 * old_n) % 7")
