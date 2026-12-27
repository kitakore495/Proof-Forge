"""New v3.23 tasks, separate from the six development loops in patch_cases."""
from experiments.leetcode_suite import Task


def case(label, family, source, pre, post):
    spec = f'[contract]\nrequires = "{pre}"\nensures = "{post}"\n'
    return Task(label, "transfer", family, source, spec)


def cases():
    yield case("meet", "converging", """def meet(n):
    lo = 0
    hi = n
    while lo < hi:
        lo += 1
        hi -= 1
    return lo
""", "old_n >= 0", "result == (old_n + 1) // 2")
    yield case("balance", "converging", """def balance(a, b):
    while a > b:
        a -= 2
        b += 1
    return b
""", "old_a >= old_b", "result == old_b + (old_a - old_b + 2) // 3")
    yield case("sweep", "signed", """def sweep(x):
    steps = 0
    while x != 0:
        if x > 0:
            x -= 1
        else:
            x += 1
        steps += 1
    return steps
""", "old_x >= -100", "(old_x >= 0 and result == old_x) or (old_x < 0 and result == -old_x)")
    yield case("zig", "phase", """def zig(n):
    i = 0
    y = 0
    while i < n:
        if i % 3 == 0:
            y += 2
        else:
            y -= 1
        i += 1
    return y
""", "old_n >= 0", "result == (3 - old_n % 3) % 3")
    yield case("bonus", "phase", """def bonus(n):
    points = 0
    while n > 0:
        if n % 4 == 0:
            points += 2
        points += 1
        n -= 1
    return points
""", "old_n >= 0", "result == old_n + 2 * (old_n // 4)")
    yield case("cross", "event", """def cross(n, k):
    pos = 0
    found = 0
    while pos < n:
        if pos == k:
            found = 1
        pos += 1
    return found
""", "old_n >= 0 and old_k >= 0", "(old_k < old_n and result == 1) or (old_k >= old_n and result == 0)")
    yield case("last", "event", """def last(n):
    i = 0
    best = 0
    while i < n:
        i += 1
        if i % 3 == 0:
            best = i
    return best
""", "old_n >= 0", "result == 3 * (old_n // 3)")
    yield case("drain", "resources", """def drain(x, y):
    pairs = 0
    while x > 0 and y > 0:
        x -= 1
        y -= 1
        pairs += 1
    return pairs
""", "old_x >= 0 and old_y >= 0", "(old_x <= old_y and result == old_x) or (old_y < old_x and result == old_y)")
    yield case("serve", "resources", """def serve(n, free):
    paid = 0
    while n > 0:
        if free > 0:
            free -= 1
        else:
            paid += 1
        n -= 1
    return paid
""", "old_n >= 0 and old_free >= 0", "(old_n <= old_free and result == 0) or (old_n > old_free and result == old_n - old_free)")
    yield case("fold", "halving", """def fold(n):
    cost = 0
    while n > 1:
        cost += n - n // 2
        n = n // 2
    return cost
""", "old_n >= 1", "result == old_n - 1")
    yield case("offset", "alignment", """def offset(n):
    pos = -2
    jumps = 0
    while pos < n:
        pos += 5
        jumps += 1
    return jumps
""", "old_n >= 0", "result == (old_n + 6) // 5")
    yield case("saw", "alignment", """def saw(n):
    level = 1
    while n > 0:
        level += 2
        if level >= 5:
            level -= 5
        n -= 1
    return level
""", "old_n >= 0", "result == (1 + 2 * old_n) % 5")
