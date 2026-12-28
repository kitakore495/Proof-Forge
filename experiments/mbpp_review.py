"""Frozen out-of-source screen. Never execute dataset code or its tests."""
import argparse
import ast
from hashlib import sha256
import json
from unittest.mock import patch

from proof_forge import core, first_match, frontend, sequence, symbolic
from pathlib import Path

from experiments.external_review import probes, normalize
from proof_forge import frequency, interval, pairs, position_ir, predicate_scan, twopass

DIGEST = "ca95deaa9a01ef0a6f439f88bcf0dd3db3563d22f22aad6cae04ebb9a8d8c8e9"


def extra(src):
    for label, parser in {
        "none": lambda s: position_ir.parse(s, '[positions]\nwhen="left == right"\nresult="none"'),
        "exists_scan": lambda s: predicate_scan.lower(s, True),
        "none_scan": lambda s: predicate_scan.lower(s, False),
        "equal_count": lambda s: pairs.parse(s, "equal"),
        "pair_count": lambda s: pairs.parse(s, "difference"),
        "interval": interval.parse,
        "two_scans": lambda s: twopass.parse(s, frequency.Goal("threshold")),
        "two_nonempty": lambda s: twopass.parse(s, frequency.Goal("max")),
    }.items():
        try:
            parser(src)
        except (ValueError, SyntaxError):
            continue
        yield label


def screen(code):
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return "SYNTAX", None, []
    names = [f.name for f in tree.body if isinstance(f, ast.FunctionDef)]
    if len(names) != 1:
        return "MODULE_GAP", None, []
    src = normalize(dict(prompt="", canonical_solution=code, entry_point=names[0]))
    if not src:
        return "MODULE_GAP", None, []
    labels = [*probes(src), *extra(src)]
    return ("UNMAPPED" if labels else "OUTSIDE_PROBES"), src, labels


# Manual translations after syntax screening. No task identifiers in the verifier.
ORDER = "(result == old_a or result == old_b or result == old_c)"
MEDIAN = " and ".join(
    f"(result {op} old_{a} or result {op} old_{b})"
    for op in ("<=", ">=") for a, b in ("ab", "bc", "ac"))
DIRECT = {
    17: ("old_a >= 0", "result == 4 * old_a"),
    89: ("old_N == old_N", "result < old_N and result + 1 >= old_N"),
    171: ("old_a >= 0", "result == 5 * old_a"),
    227: ("old_a == old_a", ORDER + " and result <= old_a and result <= old_b and result <= old_c"),
    397: ("old_a == old_a", ORDER + " and " + MEDIAN),
    435: ("old_n >= 0", "result >= 0 and result < 10 and (old_n - result) % 10 == 0"),
}


def count(src, condition):
    spec = '[counts]\nresult="n"\n[counts.when]\nn=' + json.dumps(condition)
    with patch.object(first_match, "replay", return_value=None):
        return first_match.analyze(src, spec, 0)["status"]


def assess(num, src):
    if num in DIRECT:
        pre, post = DIRECT[num]
        spec = f'[contract]\nrequires="{pre}"\nensures="{post}"'
        report = core.verify(symbolic.build(frontend.parse(src), spec))
        return dict(status="PROVED" if report.partial and report.termination else "UNKNOWN",
                    pre=pre, post=post)
    if num == 168:
        return dict(status=count(src, "value == x"))
    if num == 798:
        with patch.object(sequence, "_native", side_effect=AssertionError):
            return dict(status=sequence.analyze_scan(src, '[sequence]\ngoal="sum"', 0)["status"])
    if num == 66:
        return dict(status=count(src, "value > 0"), alternative_nonnegative=count(src, "value >= 0"))
    if num == 443:
        return dict(status="PROMPT_TEST_CONFLICT")
    if num in (242, 250, 750):
        return dict(status="TYPE_GAP")
    return dict(status="UNMAPPED")


def rows(path):
    data = path.read_bytes()
    if sha256(data).hexdigest() != DIGEST:
        raise ValueError("MBPP archive mismatch")
    tasks = json.loads(data)
    if len(tasks) != 427 or len({t["task_id"] for t in tasks}) != len(tasks):
        raise ValueError("unexpected task count")
    for task in tasks:
        status, src, labels = screen(task["code"])
        row = dict(task=task["task_id"], accepted=labels, status=status)
        if labels:
            row.update(assess(task["task_id"], src))
        yield row


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    for result in rows(parser.parse_args().archive):
        print(json.dumps(result))
