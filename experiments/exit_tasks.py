"""New constructed cases, not a claim of unseen algorithm families."""
TASKS = {
    "clock": ("mod", """def clock(t):
    while t >= 24:
        t -= 24
    return t
""", "old_t >= 0", "0 <= result and result < 24 and (old_t - result) % 24 == 0",
              "result == old_t % 24"),
    "advance": ("mod", """def advance(x):
    while x < 0:
        x += 4
    return x
""", "old_x <= 0", "result == old_x % 4",
                "result >= 0 and result < 4 and (result - old_x) % 4 == 0"),
    "rotate": ("mod", """def rotate(n):
    p = 2
    while n > 0:
        p = (p + 2) % 5
        n -= 1
    return p
""", "old_n >= 0", "result == (2 * old_n + 2) % 5",
               "result >= 0 and result < 5 and (result - 2 * old_n - 2) % 5 == 0"),
    "floor": ("bounds", """def floor(x):
    while x < 5:
        x += 1
    return x
""", "old_x >= 0", "result >= old_x and result >= 5 and (result == 5 or result == old_x)",
              "(old_x < 5 and result == 5) or (old_x >= 5 and result == old_x)"),
    "quota": ("bounds", """def quota(n, k):
    used = 0
    while n > 0 and used < k:
        used += 1
        n -= 1
    return used
""", "old_n >= 0 and old_k >= 0", "result <= old_n and result <= old_k and (result == old_n or result == old_k)",
              "(old_n <= old_k and result == old_n) or (old_n > old_k and result == old_k)"),
    "saturate": ("bounds", """def saturate(x, n):
    while n > 0:
        if x < 9:
            x += 1
        n -= 1
    return x
""", "old_n >= 0 and old_x <= 9", "(old_x + old_n <= 9 and result == old_x + old_n) or (old_x + old_n > 9 and result == 9)",
                 "result <= 9 and result <= old_x + old_n and (result == 9 or result == old_x + old_n)"),
    "fare": ("linear", """def fare(d):
    cost = 8
    while d > 0:
        d -= 1
        cost += 2
    return cost
""", "old_d >= 0", "result - 8 == old_d + old_d", "result == 8 + 2 * old_d"),
    "mix": ("linear", """def mix(x, y):
    while x > 0:
        x -= 1
        y += 4
    return y
""", "old_x >= 0", "result == old_y + 4 * old_x", "result - old_y == 2 * (old_x + old_x)"),
    "exchange": ("linear", """def exchange(n):
    x = n
    y = 0
    while n > 0:
        x += 2
        y += 3
        n -= 1
    return x - y
""", "old_n >= 0", "result == 0", "result == (old_n + 2 * old_n) - 3 * old_n"),
    "packs": ("division", """def packs(n):
    k = 0
    while n >= 6:
        n -= 6
        k += 1
    return k
""", "old_n >= 0", "result == old_n // 6", "6 * result <= old_n and old_n < 6 * result + 6"),
    "stairs": ("division", """def stairs(n):
    i = 0
    while i < n:
        i += 4
    return i
""", "old_n >= 0", "result == 4 * ((old_n + 3) // 4)",
               "result >= old_n and result < old_n + 4 and result % 4 == 0"),
    "halve": ("division", """def halve(n):
    s = 0
    while n > 1:
        n -= 2
        s += 3
    return s
""", "old_n >= 0", "result == 3 * (old_n // 2)",
              "result % 3 == 0 and 2 * result <= 3 * old_n and 3 * old_n < 2 * result + 6"),
}
