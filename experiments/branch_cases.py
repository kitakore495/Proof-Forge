"""Same contract, different implementations. Separate from integer repair."""
from dataclasses import replace
from experiments.count_suite import cases as old
from experiments.leetcode_suite import Task

SIGN = """[counts]
min_length = 1
when = { zeros = "value == 0", negatives = "value < 0" }
result = "0 if zeros > 0 else (1 if negatives % 2 == 0 else -1)"
"""


def cases():
    larger, costs, weighted = old()
    yield replace(larger, variant="branch", source=larger.source.replace(
        "return max(pos, neg)", "if neg >= pos:\n        return neg\n    return pos"))
    yield replace(costs, variant="split", source="""def costs(xs):
    a = 0
    b = 0
    for x in xs:
        if x % 3 == 1:
            a += 1
        elif x % 3 == 2:
            b += 1
    return b + a
""")
    yield replace(weighted, variant="separate", source="""def points(xs, threshold, start):
    a = 0
    b = 0
    for i, x in enumerate(xs):
        if i >= start:
            b += 1
        if x >= threshold:
            a += 1
    return a + a - b
""")
    yield Task("1822", "development", "product_sign", """def sign(nums):
    z = 0
    neg = 0
    for x in nums:
        if x == 0:
            z += 1
        elif x < 0:
            neg += 1
    if z != 0:
        return 0
    return -1 if neg % 2 == 1 else 1
""", SIGN)
    yield Task("1822", "development", "product_sign", """def sign(xs):
    parity = 0
    zero = 0
    for x in xs:
        if x < 0:
            parity = 1 - parity
        if x == 0:
            zero = 1
    return 0 if zero == 1 else 1 - 2 * parity
""", SIGN, variant="flags")
