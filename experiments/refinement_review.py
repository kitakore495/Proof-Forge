"""Offline development controls, including variants of the same problem."""
import json

from experiments.two_pass_review import EX, HALF, PEAK, cases
from proof_forge.first_match import analyze as first
from proof_forge.frequency import Goal
from proof_forge.twopass import analyze as frequency

PIVOT = (EX / "pivot.py").read_text()
SPEC = (EX / "pivot.toml").read_text()
FALLBACK = next(src for name, _, src, _ in cases() if name == "unreachable_fallback")


def reset(value):
    return FALLBACK.replace("    hits = 0", f"""        if balance == 0:
            candidate = {value}
    hits = 0""")


def controls():
    # A candidate can also inherit provenance from a DIFFERENT saved scalar.
    cached = reset(2).replace("candidate = 2", "candidate = saved").replace(
        "for x in xs:", """saved = 0
    seen = 0
    for x in xs:
        if seen == 0:
            saved = x
        seen += 1""", 1)
    yield frequency, "cached_first", cached, HALF.spec(), "PROVED"
    encoded = cached.replace("saved = x", "saved = x + 1").replace(
        "candidate = saved", "candidate = saved - 1")
    yield frequency, "encoded_first", encoded, HALF.spec(), "PROVED"
    piecewise = cached.replace("saved = x", """saved = 2 * x
            if x < 0:
                saved = -2 * x - 1""").replace("candidate = saved", """candidate = saved // 2
            if saved % 2 == 1:
                candidate = -candidate - 1""")
    yield frequency, "piecewise_first", piecewise, HALF.spec(), "UNKNOWN"
    for name, source, expected in [
        ("ordinary", FALLBACK, "PROVED"),
        ("sentinel", reset(-1), "PROVED"),
        ("constant", reset(2), "DISPROVED"),
    ]:
        yield frequency, name, source, HALF.spec(), expected
    guarded = PEAK.replace("return n - misses", """count = n - misses
    if count == 0:
        count = -1
    return count""")
    yield frequency, "guarded_max", guarded, Goal("max").spec(), "PROVED"
    yield first, "pivot", PIVOT, SPEC, "PROVED"
    yield first, "decrement_right", PIVOT.replace("if left == total - left - x:",
                                                  "total -= x\n        if left == total:"), SPEC, "PROVED"
    for name, test, goal in [
        ("overtake", "2 * left + x > total", "left > right"),
        ("even_index_negative", "i % 2 == 0 and x < 0", "index % 2 == 0 and value < 0"),
        ("skip_first", "i > 0 and left == total - left - x", "left == right"),
    ]:
        yield first, name, PIVOT.replace("left == total - left - x", test), SPEC.replace(
            "left == right", goal), "DISPROVED" if name == "skip_first" else "PROVED"
    yield first, "off_by_one", PIVOT.replace("return i", "return i + 1"), SPEC, "DISPROVED"
    yield first, "wrong_default", PIVOT.replace("return -1", "return 0"), SPEC, "DISPROVED"


if __name__ == "__main__":
    for analyze, name, source, spec, expected in controls():
        print(json.dumps(dict(case=name, expected_status=expected, **analyze(source, spec, 4)),
                         ensure_ascii=False))
