"""Offline design experiment only. No Python source is verified here."""
from itertools import combinations, product
import json

import z3 as z


def obligations():
    """Arbitrary key v and arbitrary prior index j. K is an immutable stream."""
    i, v, j, k = z.Ints("i v j k")
    integer = z.IntSort()
    keys = z.Array("keys", integer, integer)
    has = z.Array("has", integer, z.BoolSort())
    pos = z.Array("pos", integer, integer)
    results = {}

    def check(name, premise, conclusion):
        solver = z.Solver()
        solver.set(timeout=5000)
        solver.add(premise, z.Not(conclusion))
        results[name] = str(solver.check())

    def history(policy, n, h, w):
        order = {"any": True, "first": w[v] <= j, "last": w[v] >= j}[policy]
        return z.And(
            z.Implies(h[v], z.And(w[v] >= 0, w[v] < n, keys[w[v]] == v)),
            z.Implies(z.And(0 <= j, j < n, keys[j] == v), z.And(h[v], order)))

    new_has = z.Store(has, keys[i], True)
    write = z.Store(pos, keys[i], i)
    keep = z.If(has[keys[i]], pos, write)
    for policy in ("any", "first", "last"):
        check(policy+"/init", True, history(policy, 0, z.K(integer, False), pos))
        before = z.And(i >= 0, history(policy, i, has, pos))
        for action, update in (("keep", keep), ("overwrite", write)):
            check(policy+"/"+action, before, history(policy, i+1, new_has, update))
        hit = z.And(before, j >= 0, j < i, keys[j] == v)
        check(policy+"/lookup", hit, z.And(has[v], 0 <= pos[v], pos[v] < i, keys[pos[v]] == v))
        check(policy+"/near", z.And(hit, i-j <= k), i-pos[v] <= k)
        check(policy+"/long", z.And(hit, i-j >= k), i-pos[v] >= k)
    return results


def scan(stream, lookup, keep):
    seen = {}
    for i, key in enumerate(stream):
        v = lookup(key)
        if v in seen:
            yield seen[v], i
        if not keep or key not in seen:
            seen[key] = i


def compare():
    from itertools import accumulate
    counts = {}
    examples = {}

    def record(task, policy, args, ok):
        name = task+"/"+policy
        row = counts.setdefault(name, dict(total=0, mismatches=0))
        row["total"] += 1
        if not ok:
            row["mismatches"] += 1
            examples.setdefault(name, args)

    for n in range(6):
        for xs in product((-1, 0, 1), repeat=n):
            pairs = list(combinations(range(n), 2))
            same = [(a, b) for a, b in pairs if xs[a] == xs[b]]
            for policy in ("keep", "overwrite"):
                keep = policy == "keep"
                hits = list(scan(xs, lambda x: x, keep))
                record("duplicate", policy, xs, bool(hits) == bool(same))
                for k in range(4):
                    want = any(b-a <= k for a, b in same)
                    got = any(b-a <= k for a, b in hits)
                    record("near", policy, (xs, k), got == want)
                for t in range(-2, 3):
                    valid = [(a, b) for a, b in pairs if xs[a]+xs[b] == t]
                    pair = next(scan(xs, lambda x: t-x, keep), None)
                    record("two_sum", policy, (xs, t), pair in valid if valid else pair is None)
                    want = max((b-a for a, b in combinations(range(n+1), 2)
                                if sum(xs[a:b]) == t), default=0)
                    matches = scan(accumulate(xs, initial=0), lambda x: x-t, keep)
                    got = max((b-a for a, b in matches), default=0)
                    record("longest", policy, (xs, t), got == want)
    return dict(counts=counts, first_mismatch=examples)


if __name__ == "__main__":
    print(json.dumps(dict(local=obligations(), bounded=compare()), indent=2))
