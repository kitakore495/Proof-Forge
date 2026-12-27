"""Separate development probes for v3.24. No edits to the original 21."""
import json

from experiments.leetcode_review import audit
from experiments.leetcode_suite import Task


def tasks():
    yield Task("1295", "fresh", "range_union", """def even_digits(nums):
    count = 0
    for i, x in enumerate(nums):
        if (10 <= x and x < 100) or (1000 <= x and x < 10000) or x == 100000:
            count += 1
    return count
""", '[count_match]\nwhen = "(value >= 10 and value <= 99) or '
        '(value >= 1000 and value <= 9999) or value == 100000"')
    yield Task("441", "fresh", "triangular", """def rows(n):
    k = 0
    while n > k:
        k += 1
        n -= k
    return k
""", '[contract]\nrequires = "old_n >= 1"\nensures = "result >= 0 and '
        'result * (result + 1) <= 2 * old_n and '
        '2 * old_n < (result + 1) * (result + 2)"', parser="integer")
    yield Task("2529", "fresh", "two_counts", """def larger(nums):
    pos = 0
    neg = 0
    for x in nums:
        if x > 0:
            pos += 1
        elif x < 0:
            neg += 1
    return max(pos, neg)
""", None, "maximum of two predicate counts")
    yield Task("1539", "fresh", "moving_threshold", """def missing(arr, k):
    answer = k
    for x in arr:
        if x <= answer:
            answer += 1
    return answer
""", None, "strictly increasing positive inputs and missing-value rank")


if __name__ == "__main__":
    for t in tasks():
        print(json.dumps(audit(t)), flush=True)
