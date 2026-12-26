"""Two historical and four new integer loops for a small pilot."""
from experiments.leetcode_suite import Task, tasks, controls


def cases():
    for t in (*tasks(), *controls()):
        if t.key in {"1523/primary", "2739/expanded"}:
            yield t
    yield Task("tier", "new", "tariff", """def price(n, quota):
    cost = 0
    used = 0
    while used < n:
        if used < quota:
            cost += 2
        else:
            cost += 5
        used += 1
    return cost
""", """[contract]
requires = "old_n >= 0 and old_quota >= 0"
ensures = "(old_n <= old_quota and result == 2 * old_n) or (old_n > old_quota and result == 5 * old_n - 3 * old_quota)"
""")
    yield Task("alternate", "new", "phase", """def pulses(n):
    output = 0
    phase = 0
    while n > 0:
        if phase == 0:
            output += 3
            phase = 1
        else:
            output += 1
            phase = 0
        n -= 1
    return output
""", """[contract]
requires = "old_n >= 0"
ensures = "result == 2 * old_n + old_n % 2"
""")
    yield Task("saturate", "new", "capacity", """def stored(n, cap):
    level = 0
    while n > 0:
        level += 3
        if level > cap:
            level = cap
        n -= 1
    return level
""", """[contract]
requires = "old_n >= 0 and old_cap >= 0"
ensures = "(3 * old_n <= old_cap and result == 3 * old_n) or (3 * old_n > old_cap and result == old_cap)"
""")
    yield Task("chunks", "new", "remainder", """def charge(n):
    cost = 0
    while n > 0:
        if n >= 4:
            n -= 4
            cost += 7
        else:
            cost += 2 * n
            n = 0
    return cost
""", """[contract]
requires = "old_n >= 0"
ensures = "result == 7 * (old_n // 4) + 2 * (old_n % 4)"
""")
