"""Offline audit of trusted repository fixtures only. No user program inputs."""
import ast
from collections import Counter
from dataclasses import replace
from itertools import combinations, product
import json
from random import Random

import z3

from experiments.pair_review import programs
from experiments.v4_review import evaluate as verify_task
from proof_forge.frontend import parse
from proof_forge.interpreter import run
from proof_forge.ir import While
from proof_forge.symbolic import execute, term

SEED = 45017


def arrays():
    for n in range(6):
        for xs in product((-2, -1, 0, 1, 2), repeat=n):
            yield list(xs)
    big = 2**80
    yield [big, -big, 0, big+1, -big-1]
    yield [big] * 6


def cases(key):
    if key == "2651":
        yield from product(range(1, 24), range(1, 25))
    elif key == "1523":
        yield from ((a, b) for b in range(40) for a in range(b+1))
    elif key == "1688":
        yield from ((n,) for n in range(1, 257))
    elif key == "2739":
        yield from product(range(1, 50), range(1, 16))
    elif key == "704":
        for xs in sorted({tuple(sorted(a)) for a in arrays()}):
            for k in range(-3, 4):
                yield list(xs), k
    elif key == "560":
        for xs in arrays():
            for k in range(-3, 4):
                yield xs, k
    else:
        for xs in arrays():
            if not xs and key in {"53", "121", "1732", "485", "2016", "1749"}:
                continue
            if key != "2270" or len(xs) >= 2:
                yield (xs,)


def oracle(key, xs, k=None):
    """Independent definitions, not the verifier's executable specifications."""
    if key == "2651":
        return (xs+k) % 24
    if key == "1523":
        return sum(i % 2 for i in range(xs, k+1))
    if key == "1688":
        return xs-1
    if key == "2739":
        fuel, distance = xs, 0
        while fuel:
            fuel -= 1
            distance += 10
            if distance % 50 == 0 and k:
                k -= 1
                fuel += 1
        return distance
    if key == "704":
        return xs.index(k) if k in xs else -1
    if key in ("724", "1991"):
        return next((i for i in range(len(xs)) if sum(xs[:i]) == sum(xs[i+1:])), -1)
    if key == "2270":
        return sum(sum(xs[:i]) >= sum(xs[i:]) for i in range(1, len(xs)))
    if key == "17.10":
        return next((x for x, n in Counter(xs).items() if 2*n > len(xs)), -1)
    if key in ("121", "2016"):
        return max([0 if key == "121" else -1] +
                   [b-a for a, b in combinations(xs, 2) if b > a])
    if key == "1732":
        return max(sum(xs[:i]) for i in range(len(xs)+1))
    if key == "198":
        return max(sum(x for i, x in enumerate(xs) if mask >> i & 1)
                   for mask in range(1 << len(xs)) if not mask & (mask >> 1))
    segments = [xs[i:j] for i, j in combinations(range(len(xs)+1), 2)]
    if key == "53":
        return max(map(sum, segments))
    if key == "1749":
        return max(abs(sum(s)) for s in segments)
    if key == "485":
        return max([0]+[len(s) for s in segments if all(x == 1 for x in s)])
    if key == "560":
        return sum(sum(s) == k for s in segments)
    raise ValueError(key)


def rename(source):
    tree = ast.parse(source)
    fn = tree.body[0]
    # Contract variables (old_n, etc.) refer to the public parameter names.
    params = {a.arg for a in fn.args.args}
    names = [n.id for n in ast.walk(fn) if isinstance(n, ast.Name)
             and isinstance(n.ctx, ast.Store) and n.id not in params]
    mapping = {name: f"state_{i}" for i, name in enumerate(dict.fromkeys(names))}
    if set(mapping.values()) & params:
        raise ValueError("parameter collision")
    for n in ast.walk(fn):
        if isinstance(n, ast.Name):
            n.id = mapping.get(n.id, n.id)
    return ast.unparse(tree)


def fixed():
    for task in programs():
        if task.spec is None:
            continue
        functions = []
        for src in (task.source, rename(task.source)):
            row = verify_task(replace(task, source=src), "audit")
            if row["status"] != "PROVED" or row["replay"]["status"] != "PROVED":
                raise AssertionError((task.key, row["status"]))
            # Only trusted, fixed project examples reach this call.
            scope = {}
            exec(compile(src, "<fixed fixture>", "exec"), scope)
            functions.append(scope[ast.parse(src).body[0].name])
        count = 0
        for args in cases(task.number):
            want = oracle(task.number, *args)
            for f in functions:
                got = f(*(arg.copy() if isinstance(arg, list) else arg for arg in args))
                if type(got) is not int or got != want:
                    raise AssertionError((task.number, args, got, want))
            count += 1
        yield dict(key=task.number, inputs=count, programs=2, native=2*count)


def generated(seed=SEED, count=80):
    """Compare concrete and symbolic IR with CPython at every loop head."""
    rng = Random(seed)
    iterations = executions = 0
    for index in range(count):
        a, b, c = (rng.randint(-9, 9) for _ in range(3))
        d = rng.randint(1, 9)
        op = rng.choice(["<", "<=", ">", ">=", "==", "!="])
        src = f"""def kernel(x, n):
    y = -x + {c}
    while n > 0:
        if (x % {d} {op} {b} or y < 0) and not n == 2:
            x += ({a} * y - x) // {d}
            y = x % {d} - y
        else:
            y -= ({b} * x + y) % {d}
            x = -y + x // {d}
        n -= 1
    return {c} * x - y
"""
        scope = {}
        # A recording statement only reads locals, before the first step
        # and after every subsequent update (including the final exit).
        traced = src.replace("    while", "    record(x,n,y)\n    while").replace(
            "        n -= 1", "        n -= 1\n        record(x,n,y)")
        native = []
        scope["record"] = lambda x, n, y: native.append((x, n, y))
        exec(compile(traced, "<generated fixture>", "exec"), scope)
        fn = parse(src)
        loop = fn.body[1]
        if not isinstance(loop, While):
            raise AssertionError(index)
        names = ("x", "n", "y")
        symbols = dict(zip(names, z3.Ints("x n y")))
        entry = execute(fn.body[:1], {k: symbols[k] for k in fn.params})
        after = execute(loop.body, symbols)
        guard, output = term(loop.condition, symbols), term(fn.result, symbols)
        for x in (-2**80, -10, -1, 0, 1, 9, 2**80+1):
            for n in (0, 1, 2, 5):
                native.clear()
                expected = scope["kernel"](x, n)
                path = []
                observed = run(fn, x, n, trace=lambda line, i, env: path.append(tuple(env[k] for k in names)))
                if observed != expected or path != native:
                    raise AssertionError((seed, index, x, n, "concrete", path, native))
                pair = [(symbols["x"], z3.IntVal(x)), (symbols["n"], z3.IntVal(n))]
                def value(expr):
                    return z3.simplify(z3.substitute(expr, *pair))
                state = tuple(value(entry[k]).as_long() for k in names)
                for i, actual in enumerate(native):
                    pair = [(symbols[k], z3.IntVal(t)) for k, t in zip(names, state)]
                    if state != actual or not z3.is_true(z3.simplify(value(guard) == (i < n))):
                        raise AssertionError((seed, index, x, n, i, state, actual))
                    if i < n:
                        state = tuple(value(after[k]).as_long() for k in names)
                        iterations += 1
                if value(output).as_long() != expected:
                    raise AssertionError((seed, index, x, n, "symbolic"))
                executions += 1
    return dict(seed=seed, programs=count, inputs=executions, steps=iterations)


if __name__ == "__main__":
    print(json.dumps(generated()), flush=True)
    for result in fixed():
        print(json.dumps(result), flush=True)
