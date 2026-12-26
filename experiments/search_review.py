"""New finite-domain development fixtures. No user-supplied source is executed."""
import json
from collections import Counter

from .mutations import reference, validate, timed
from proof_forge.check_cli import bounded
from proof_forge.boundaries import probe
from proof_forge.frontend import parse

# Two independent edits per reference. No hand-supplied probe values.
CASES = {
    "rebate": ("""def rebate(n):
    k = 0
    while n >= 43:
        k += 1
        n -= 43
    if k >= 47:
        k -= 3
    return k
""", "old_n // 43 - 3 * ((old_n + 2075) // 4096)",
               lambda n: n // 43 - 3 * int(n >= 2021),
               [(">= 47", "> 47"), ("-= 3", "-= 2")]),
    "meter": ("""def meter(n):
    units = 0
    while n >= 19:
        units += 1
        n -= 19
    if units >= 17:
        units += 2
    return units
""", "old_n // 19 + 2 * ((old_n + 3773) // 4096)",
              lambda n: n // 19 + 2 * int(n >= 323),
              [(">= 17", ">= 16"), ("-= 19", "-= 20")]),
    "stamp": ("""def stamp(n):
    ticks = 0
    while n >= 23:
        ticks += 1
        n -= 23
    if ticks == 18 and n == 7:
        ticks += 1
    return ticks
""", "old_n // 23 + (old_n + 3675) // 4096 - (old_n + 3674) // 4096",
              lambda n: n // 23 + int(n == 421),
              [("n == 7", "n == 8"), ("ticks == 18", "ticks == 19")]),
    "wrap": ("""def wrap(n):
    while n > 31:
        n -= 31
    return n
""", "old_n - 31 * ((old_n + 30) // 31) + 31 * ((old_n + 4095) // 4096)",
             lambda n: (n - 1) % 31 + 1 if n else 0,
             [("> 31", ">= 31"), ("-= 31", "-= 30")]),
}


def boundary(source, spec):
    text = spec + '\n[proof]\ninvariant = "0 == 0"\nrank = "0"\n'
    evidence, stats = probe(source, text, parse(source), 100)
    if not evidence:
        return dict(status="NO_HIT", stats=stats)
    if evidence.status != "VIOLATION":
        raise ValueError(evidence.status)
    return dict(status="DISPROVED", input=evidence.inputs[0], actual=evidence.actual,
                expected=evidence.expected, stats=stats)


def evaluate():
    for name, (base, target, oracle, edits) in CASES.items():
        spec = f'[contract]\nrequires = "old_n >= 0 and old_n <= 4095"\nensures = "result == {target}"\n'
        for i, edit in enumerate([None, *edits]):
            if edit and base.count(edit[0]) != 1:
                raise ValueError("ambiguous edit")
            src = base.replace(*edit) if edit else base
            _, wrong = reference(name, src, spec, oracle)
            if bool(wrong) != bool(edit):
                raise AssertionError((name, i))
            results = {"boundary": timed(boundary, src, spec)}
            validate(results, wrong)
            for key, depth in (("fixed8", 8), ("fixed32", 32), ("auto", None)):
                job = dict(source=src, spec=spec, bound=depth, budget_ms=5000,
                           candidates=None, deepseek=False)
                result = timed(bounded, job)
                validate({"check": result}, wrong)
                results[key] = result
            yield dict(case=f"{name}_{i}", first_bad=min(wrong, default=None),
                       bad=len(wrong), results=results)


if __name__ == "__main__":
    rows = list(evaluate())
    counts = {k: dict(Counter(r["results"][k]["status"] for r in rows if r["bad"]))
              for k in rows[0]["results"]}
    print(json.dumps(dict(counts=counts, rows=rows), ensure_ascii=False, indent=2))
