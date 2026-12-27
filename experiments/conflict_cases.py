"""Controlled pilot. No task names enter the verifier."""
from experiments.transfer_cases import case


def tasks():
    yield case("pipeline", "delay", """def pipeline(n):
    x = 0
    y = 0
    z = 0
    while n > 0:
        z = y
        y = x
        x += 1
        n -= 1
    return z
""", "old_n >= 2", "result == old_n - 2")
    yield case("cycle", "periodic", """def cycle(n):
    a = 0
    b = 1
    while n > 0:
        c = b
        b = a
        a = c
        n -= 1
    return a
""", "old_n >= 0", "result == old_n % 2")
    yield case("drain", "threshold", """def drain(n, fuel):
    while n > 0:
        if fuel >= 3:
            fuel -= 3
        n -= 1
    return fuel
""", "old_n >= 0 and old_fuel >= 0",
               "(old_fuel >= 3 * old_n and result == old_fuel - 3 * old_n) or "
               "(old_fuel < 3 * old_n and result == old_fuel % 3)")
    yield case("pulse", "periodic", """def pulse(n):
    ticks = 0
    while n > 0:
        if n % 3 == 0:
            ticks += 1
        n -= 1
    return ticks
""", "old_n >= 0", "result == old_n // 3")
    yield case("target", "distance", """def target(n, x):
    while n > 0:
        if x > 0:
            x -= 1
        else:
            x += 1
        n -= 1
    return x
""", "old_n >= 0 and old_x >= 0",
               "(old_x >= old_n and result == old_x - old_n) or "
               "(old_x < old_n and result == (old_n - old_x) % 2)")
    yield case("coupon", "resource", """def coupon(n):
    tickets = 0
    bonus = 0
    while n > 0:
        bonus += 1
        if bonus == 4:
            bonus = 0
            tickets += 1
        n -= 1
    return tickets
""", "old_n >= 0", "result == old_n // 4")
