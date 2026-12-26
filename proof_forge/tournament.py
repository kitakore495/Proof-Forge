"""LeetCode 1688. The model covers every positive input, without an upper bound."""
import z3

from .core import Loop


def tournament(case="correct"):
    original, n, t = z3.Ints("N n t")
    invariant = z3.And(n >= 1, t + n == original)
    rank = n - 1
    pre = original >= 1
    if case == "weak":
        invariant = z3.And(n >= 1, t >= 0)
    elif case == "flat":
        rank = z3.IntVal(0)
    elif case == "empty":
        pre = z3.And(pre, original < 1)
    elif case != "correct":
        raise ValueError(f"Unknown demonstration: {case}")

    return Loop(
        inputs=(original,), state=(n, t), pre=pre, init=(original, z3.IntVal(0)),
        guard=n > 1,
        # Both expressions read the OLD n. Z3 / on integer terms is integer division.
        step=((n + 1) / 2, t + n / 2),
        post=t == original - 1, invariant=invariant, rank=rank,
    )
