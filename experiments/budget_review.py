"""First-round model proposals versus bounded local repair. Offline by default."""
import argparse
from itertools import islice
import json

from experiments.adaptive_review import ROOT, read, score
from experiments.budget_cases import LIMIT, cases
from experiments.literal_review import neighbors
from experiments.patch_review import eligible, judge, trial
from proof_forge.frontend import parse
from proof_forge.synthesis import attempt


def review(task, index, archive=None, key=None):
    row = trial(task, index, key, archive)
    if not row["eligible"]:
        return row
    seed = row["seed"]
    model = attempt(parse(task.source), task.spec, seed["invariant"], seed["rank"], 1000).model
    if (not eligible(dict(status=row["baseline"], selected=seed))
            or judge(model)["checks"] != seed["checks"]
            or set(row["responses"]) != {"replace", "append"}):
        raise ValueError("invalid baseline or responses")
    row["repairs"] = {}
    for mode, answer in row["responses"].items():
        first = score(task, seed, answer)
        edits = []
        if first["status"] == "UNKNOWN":
            for text in islice(neighbors(answer["condition"]), LIMIT):
                edits.append(dict(condition=text, **score(task, seed, {"condition": text})))
        row["repairs"][mode] = dict(first=first, edits=edits)
    return row


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--deepseek", action="store_true")
    args = parser.parse_args()
    key = None
    suite = list(cases())
    if args.deepseek:
        from proof_forge.provider import configured_key
        key = configured_key()
        if not key:
            parser.error("missing provider key")
        rows = [None] * len(suite)
    else:
        rows = read(ROOT / "local_edit_samples.jsonl")
    for i, (task, row) in enumerate(zip(suite, rows, strict=True)):
        print(json.dumps(review(task, i, row, key)), flush=True)
