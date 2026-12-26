"""Counting controls. Deliberately includes errors in the valid input domain."""
import json

from experiments.two_pass_review import EX
from proof_forge.first_match import analyze


SPLIT = (EX / "split_count.py").read_text()
SPEC = (EX / "split_count.toml").read_text()


def cases():
    yield "split", SPLIT, SPEC, True
    doubled = SPLIT.replace("        right -= x\n", "").replace("left >= right", "2 * left >= right")
    yield "twice_prefix", doubled, SPEC, True
    yield "complement", SPLIT.replace("answer = 0", "answer = n").replace(
        "if i < n - 1 and left >= right:", "if i >= n - 1 or left < right:").replace(
        "answer += 1", "answer -= 1"), SPEC, True
    yield "other_predicate", SPLIT.replace("i < n - 1 and left >= right", "i % 2 == 0 and x < 0"), (
        '[count_match]\nwhen = "index % 2 == 0 and value < 0"'), True
    yield "include_last", SPLIT.replace("i < n - 1 and ", ""), SPEC, False
    yield "strict", SPLIT.replace(">=", ">"), SPEC, False
    yield "wrong_side", SPLIT.replace("left >= right", "left - x >= right"), SPEC, False
    yield "double_count", SPLIT.replace("answer += 1", "answer += 2"), SPEC, False


if __name__ == "__main__":
    for case, source, spec, correct in cases():
        print(json.dumps(dict(case=case, correct=correct, **analyze(source, spec, 4)), ensure_ascii=False))
