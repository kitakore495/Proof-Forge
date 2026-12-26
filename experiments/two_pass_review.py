"""Developer diagnostics, not a blind benchmark. No model or network."""
import json
from pathlib import Path

from proof_forge.frequency import Goal
from proof_forge.twopass import analyze


EX = Path(__file__).resolve().parents[1] / "examples"
VOTE = (EX / "majority.py").read_text()
PEAK = (EX / "peak_count.py").read_text()
HALF = Goal("threshold")


def cases():
    yield "majority", HALF, VOTE, True
    yield "renamed", HALF, VOTE.replace("balance", "b").replace("candidate", "v"), True
    yield "reverse_balance", HALF, VOTE.replace("balance += 1", "balance += -1").replace("balance -= 1", "balance -= -1"), True
    yield "double_votes", HALF, VOTE.replace("balance += 1", "balance += 2").replace(
        "balance -= 1", "balance -= 2"), True
    yield "length_first", HALF, VOTE.replace("for x in xs:", "n = 0\n    for x in xs:\n        n += 1",
                                           1).replace("len(xs)", "n"), True
    yield "two_thirds", Goal("threshold", 2, 3), VOTE.replace(
        "2 * hits > len(xs)", "3 * hits > 2 * len(xs)"), True
    yield "three_fifths", Goal("threshold", 3, 5), VOTE.replace(
        "2 * hits > len(xs)", "5 * hits > 3 * len(xs)"), True
    yield "max_by_misses", Goal("max"), PEAK, True
    yield "min_by_misses", Goal("min"), PEAK.replace("max(", "min("), True
    yield "last", Goal("last"), PEAK.replace("max(peak, x)", "x"), True
    yield "first", Goal("first"), PEAK.replace("max(peak, x)", "peak"), True
    yield "triple_votes", HALF, VOTE.replace("balance += 1", "balance += 3").replace(
        "balance -= 1", "balance -= 3"), True
    yield "extra_guard", HALF, VOTE.replace("2 * hits >", "balance > 0 and 2 * hits >"), True
    yield "unreachable_fallback", HALF, VOTE.replace(
        "return answer", "if hits == 0 and len(xs) > 0:\n        answer = candidate\n    return answer"), True
    yield "ties_accepted", HALF, VOTE.replace("2 * hits >", "hits > 0 and 2 * hits >="), False
    yield "wrong_cancellation", HALF, VOTE.replace("balance -= 1", "balance += 1"), False
    yield "lose_first_hit", HALF, VOTE.replace("hits = 0", "hits = -1"), False
    yield "stale_count", HALF, VOTE.replace("hits = 0", "hits = balance"), False
    yield "key_overwrite", HALF, VOTE.replace("hits = 0", "candidate = 0\n    hits = 0"), False
    yield "wrong_extreme", Goal("min"), PEAK, False
    yield "wrong_count", Goal("max"), PEAK.replace("n - misses", "misses"), False


if __name__ == "__main__":
    for name, goal, source, correct in cases():
        info = analyze(source, goal.spec(), 8)
        print(json.dumps(dict(case=name, correct=correct, **info), ensure_ascii=False))
