"""Fixed finite-domain fixtures. All loops decrease by a positive constant."""
import random

DOMAIN = range(4096)
SMOKE = (0, 1, 2, 3, 5, 8, 10, 16, 100, 1000)
SEED = 3812
BOUND = 8
BUDGET_MS = 5000

# Source, specification, independent executable oracle, boundary anchors, single edits.
CASES = {
    "pages": ("""def pages(n):
    pages = 0
    while n > 0:
        pages += 1
        n -= 257
    return pages
""", "(old_n + 256) // 257", lambda n: n // 257 + int(n % 257 != 0), (257, 514),
              [("guard", "n > 0", "n >= 0"), ("stride", "257", "256"),
               ("count", "pages += 1", "pages += 2"), ("same", "n > 0", "n >= 1")]),
    "shipping": ("""def shipping(n):
    if n >= 799:
        cost = 0
    else:
        cost = 12
    return cost
""", "12 * (1 - (old_n + 3297) // 4096)", lambda n: 0 if n >= 799 else 12, (799,),
                 [("edge", "n >= 799", "n > 799"), ("threshold", "799", "789"),
                  ("fee", "cost = 12", "cost = 10")]),
    "bonus": ("""def bonus(n):
    full = n // 113
    extra = 0
    if n % 113 >= 80:
        extra = 1
    return 2 * full + extra
""", "old_n // 113 + (old_n + 33) // 113",
              lambda n: 2 * (n // 113) + int(n % 113 >= 80), (80, 113, 193),
              [("edge", ">= 80", "> 80"), ("divisor", "n // 113", "n // 112"),
               ("branch", "extra = 1", "extra = 0")]),
    "rollover": ("""def rollover(n):
    while n >= 61:
        n -= 61
    return n
""", "old_n % 61", lambda n: divmod(n, 61)[1], (61, 122),
                 [("edge", ">= 61", "> 61"), ("step", "-= 61", "-= 60"),
                  ("same", ">= 61", "> 60")]),
    "billing": ("""def billing(n):
    count = 0
    while n >= 97:
        count += 1
        n -= 97
    if count >= 13:
        count -= 1
    return count
""", "old_n // 97 - (old_n + 2835) // 4096",
                lambda n: n // 97 - int(n >= 1261), (97, 1261),
                [("late", ">= 13", "> 13"), ("threshold", ">= 13", ">= 12"),
                 ("branch", "count -= 1", "count += 1")]),
}


def variants():
    for family, (source, goal, oracle, anchors, edits) in CASES.items():
        contract = ('[contract]\nrequires = "old_n >= 0 and old_n <= 4095"\n'
                    f'ensures = "result == {goal}"\n')
        yield family, "control", source, contract, oracle, anchors
        for name, old, new in edits:
            if source.count(old) != 1:
                raise ValueError("ambiguous edit")
            yield family, name, source.replace(old, new), contract, oracle, anchors


def suites(anchors):
    edges = list(dict.fromkeys(x for delta in range(33)
                               for n in (0, 4095, *anchors)
                               for x in (n - delta, n + delta) if x in DOMAIN))
    return dict(smoke=SMOKE, random64=random.Random(SEED).sample(DOMAIN, 64),
                boundary64=edges[:64])
