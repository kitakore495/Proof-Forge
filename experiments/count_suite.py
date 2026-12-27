"""Frozen Python implementations. Count names are independent of program variables."""
from experiments.fresh_review import tasks
from experiments.leetcode_suite import Task

SIGN = """[counts]
when = { positive = "value > 0", negative = "value < 0" }
result = "max(positive, negative)"
"""
RESIDUES = """[counts]
when = { one = "value % 3 == 1", two = "value % 3 == 2" }
result = "one + two"
"""
COMPARE = """[counts]
when = { above = "value >= threshold", recent = "index >= start" }
result = "2 * above - recent"
"""


def cases():
    original = next(t for t in tasks() if t.number == "2529")
    yield Task("2529", "development", "sign", original.source, SIGN)
    yield Task("3190", "development", "residue", """def operations(nums):
    cost = 0
    for x in nums:
        if x % 3 != 0:
            cost += 1
    return cost
""", RESIDUES)
    yield Task("overlap", "development", "weighted", """def points(xs, threshold, start):
    score = 0
    for i, x in enumerate(xs):
        if x >= threshold:
            score += 2
        if i >= start:
            score -= 1
    return score
""", COMPARE)
