"""Post-design diagnostics. The control retains the same frontend."""
import json
from unittest.mock import patch

from experiments.leetcode_suite import EX
from proof_forge.sequence import analyze_scan


def cases():
    for name, target, change in [
            ("split_choice", "gap1", ("skip + x", "take + x")),
            ("clipped_tail", "nonempty", ("nums[0]", "0"))]:
        yield name, target, (EX / (name + ".py")).read_text(), change
    yield "gap2", "gap2", """def spaced(xs):
    older, skip, take = 0, 0, 0
    for value in xs:
        older, skip, take = skip, max(skip, take), older + value
    return max(skip, take)
""", ("older + value", "skip + value")
    yield "partition", "maximum", """def peak(xs):
    left = xs[0]
    right = xs[0]
    for x in xs:
        if x < 0:
            left = max(x, left)
        else:
            right = max(x, right)
    return max(left, right)
""", ("return max", "return min")
    yield "profit_split", "profit", """def trade(xs):
    low = xs[0]
    even, odd = 0, 0
    for x in xs:
        low = min(x, low)
        if x % 2 == 0:
            even = max(even, x - low)
        else:
            odd = max(odd, x - low)
    return max(even, odd)
""", ("odd = max", "odd = min")
    yield "shifted", "gap1", """def offset(xs):
    gain, rest = 5, 5
    for x in xs:
        gain, rest = rest + x, max(gain, rest)
    return max(gain - 5, rest - 5)
""", ("gain - 5", "gain - 4")


def evaluate(name, target, source, change):
    spec = f'[sequence]\ngoal="{target}"'
    with patch("proof_forge.relations.prune", return_value=[]):
        baseline = analyze_scan(source, spec, 5)
    result = analyze_scan(source, spec, 5)
    if result["status"] == "PROVED":
        verified = analyze_scan(source, result["proof"], 0)
        if verified.get("method") != "supplied":
            raise ValueError("proof did not replay as supplied")
    broken = analyze_scan(source.replace(*change), result.get("proof", spec), 5)
    if broken["status"] != "DISPROVED" or result["status"] not in ("PROVED", "UNKNOWN"):
        raise ValueError(f"unexpected result: {name}")
    return dict(name=name, without=baseline["status"], status=result["status"],
                method=result.get("method"), rules=result.get("relations"),
                broken=broken["status"], witness=broken["evidence"])


if __name__ == "__main__":
    for case in cases():
        print(json.dumps(evaluate(*case)), flush=True)
