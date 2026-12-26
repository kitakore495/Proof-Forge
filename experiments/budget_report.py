"""Descriptive paired results, counting each program once per arm."""
import argparse
from collections import Counter
import json
from pathlib import Path

from .budget import ARMS, evaluate


def summarize(rows):
    rows = list(rows)
    if not rows:
        raise ValueError("empty experiment")
    output = {}
    for arm in ARMS:
        outcomes, violations = Counter(), Counter()
        solved, tokens = [], 0
        for row in rows:
            data = row["arms"][arm]
            if data["win"]:
                solved.append(row["case"])
            tokens += data["tokens"]
            for slot in data["results"]:
                outcomes[slot["status"]] += 1
                if slot["status"] == "FAIL":
                    # Each hint is checked against two equivalent targets.
                    # Count each failing obligation once per candidate.
                    violations.update({k for col in slot["checks"]
                                       for k, status in col.items() if status == "sat"})
        output[arm] = dict(solved=solved, count=len(solved), tokens=tokens,
                           outcomes=outcomes, violations=violations)
    for baseline in ("AA", "BB"):
        ab, repeat = (set(output[k]["solved"]) for k in ("AB", baseline))
        output["AB_vs_" + baseline] = dict(gained=sorted(ab - repeat), lost=sorted(repeat - ab))
    output["mean_delta"] = sum(r["delta"] for r in rows) / len(rows)
    output["families"] = {}
    for family in sorted({r["family"] for r in rows}):
        group = [r for r in rows if r["family"] == family]
        output["families"][family] = {a: sum(r["arms"][a]["win"] for r in group) for a in ARMS}
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    print(json.dumps(summarize(evaluate(parser.parse_args().path)), indent=2, sort_keys=True))
