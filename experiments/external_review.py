"""Static-only HumanEval coverage probe. No dataset imports, tests or execution."""
import argparse
import ast
import gzip
from hashlib import sha256
import json
from pathlib import Path

from proof_forge import frontend, sequence, first_match, position_ir
from proof_forge.check_cli import bounded

DIGEST = "b796127e635a67f93fb35c04f4cb03cf06f38c8072ee7cee8833d7bee06979ef"
GOALS = {
    35: '[sequence]\ngoal="maximum"',
    53: '[contract]\nrequires="old_x == old_x"\nensures="result == old_x + old_y"',
}


def normalize(row):
    module = ast.parse(row["prompt"] + row["canonical_solution"])
    if any(not isinstance(n, (ast.ImportFrom, ast.Import, ast.FunctionDef)) for n in module.body):
        return None
    functions = [n for n in module.body if isinstance(n, ast.FunctionDef)]
    if len(functions) != 1 or functions[0].name != row["entry_point"]:
        return None
    f = functions[0]
    if ast.get_docstring(f) is not None:
        del f.body[0]
    f.returns = None
    for a in f.args.args:
        a.annotation = None
    return ast.unparse(f)


def probes(src):
    parsers = {
        "integer": frontend.parse,
        "scalar_scan": lambda s: sequence.parse_scan(s, "maximum"),
        "first": first_match.parse,
        "count": lambda s: first_match.parse(s, True, True),
        "positions": lambda s: position_ir.parse(s, '[positions]\nwhen="left == right"\nresult="exists"'),
        "pair": lambda s: position_ir.parse(s, '[positions]\nwhen="left == right"\nresult="pair"'),
    }
    for label, parser in parsers.items():
        try:
            parser(src)
        except (ValueError, SyntaxError):
            continue
        yield label


def adapted(src, goal):
    from unittest.mock import patch
    from proof_forge import predicate_scan
    # In-process proof only. Disallow every native replay path of this mode.
    with patch.object(first_match, "_native", side_effect=AssertionError), patch.object(
            predicate_scan, "native", side_effect=AssertionError):
        return predicate_scan.analyze(src, goal, 0)["status"]


def rows(path, followup=False):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != DIGEST:
        raise ValueError("HumanEval archive mismatch")
    tasks = [json.loads(line) for line in gzip.decompress(raw).splitlines()]
    if [r["task_id"] for r in tasks] != [f"HumanEval/{i}" for i in range(164)]:
        raise ValueError("unexpected dataset")
    for num, row in enumerate(tasks):
        src = normalize(row)
        accepted = list(probes(src)) if src else []
        result = dict(task=num, accepted=accepted,
                      status="UNMAPPED" if accepted else ("OUTSIDE_PROBES" if src else "MODULE_GAP"))
        if num in GOALS:
            # Bound zero only for the manually reviewed integer/maximum tasks.
            # Do not submit the rest to automatic replay.
            job = dict(source=src, spec=GOALS[num], bound=0, budget_ms=15000,
                       deepseek=False, candidates=None)
            r = bounded(job)
            result.update(status=r["status"], identity=r["identity"])
            if r["status"] == "PROVED":
                check = bounded(dict(job, recheck=json.dumps(r)))
                if check["status"] != "PROVED" or not check.get("rechecked"):
                    raise AssertionError(num)
                result["rechecked"] = check["rechecked"]
        if followup and src:
            from proof_forge.predicate_scan import lower
            for positive in (True, False):
                try:
                    lower(src, positive)
                except (ValueError, SyntaxError):
                    continue
                result["decision_shape"] = "exists" if positive else "none"
            goals = {3: '[predicate_scan]\nresult="exists"\nwhen="left + value < 0"',
                     52: '[predicate_scan]\nresult="none"\nwhen="value >= t"'}
            if num in goals:
                result["after_inspection"] = adapted(src, goals[num])
        yield result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    parser.add_argument("--followup", action="store_true")
    args = parser.parse_args()
    for result in rows(args.archive, args.followup):
        print(json.dumps(result))
