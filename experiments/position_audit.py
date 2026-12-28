"""Cross-check only the trusted development functions, never external code."""
import ast
from itertools import combinations, product
import json

from experiments.position_review import CASES, example
from proof_forge.position_ir import parse
from proof_forge.position_replay import concrete
from proof_forge.positions import analyze


def oracle(name, xs, k):
    pairs = list(combinations(range(len(xs)), 2))
    if name == "all_distinct":
        return len(xs) == len(set(xs))
    if name == "gap_exists":
        return any(a-b == k for a in xs for b in xs)
    if name == "recent_event":
        return any(xs[a] == xs[b] and b-a <= k for a, b in pairs)
    tests = {
        "spaced_event": lambda a, b: xs[a] == xs[b] and b-a >= k,
        "find_pair": lambda a, b: xs[a]+xs[b] == k,
        "slot_collision": lambda a, b: (xs[a]-xs[b]) % 16 == 0,
        "drift": lambda a, b: xs[b]-xs[a] == b-a,
    }
    return [[a, b] for a, b in pairs if tests[name](a, b)]


def review(name):
    src, spec = example(name)
    scan = parse(src, spec)
    result = analyze(src, spec, 0)
    if result["status"] != "PROVED":
        raise AssertionError(name)
    scope = {}
    exec(compile(ast.parse(src), "<trusted>", "exec"), scope)
    fn = scope[scan.name]
    values = (-17, -1, 0, 1, 16)
    count = 0
    for n in range(6):
        for xs in product(values, repeat=n):
            for k in (range(-2, 5) if scan.args[1:] else [None]):
                params = dict(zip(scan.args[1:], [k]))
                answer = fn(list(xs), *params.values())
                got, _ = concrete(scan, xs, params)
                expected = oracle(name, xs, k)
                ok = (answer in expected if expected else answer == []) if scan.pair else answer is expected
                if not ok or type(got) is not type(answer) or got != answer:
                    raise AssertionError((name, xs, k, got, answer, expected))
                count += 1
    return dict(name=name, policy=result["policy"], calls=count)


if __name__ == "__main__":
    for case in ["find_pair", *CASES]:
        print(json.dumps(review(case)), flush=True)
