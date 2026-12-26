"""Secondary diagnostics only. Never overwrite frozen responses or primary results."""
import argparse
from itertools import combinations
import json
from pathlib import Path
import re

import z3

from .public_inv import jobs, evaluate
from proof_forge.invtrack import proposal, verify, search
from proof_forge.core import query


def audit(path):
    primary = {r["case"]: r for r in evaluate(path)}
    samples = {row["case"]: row for row in map(json.loads, path.read_text(encoding="utf8").splitlines())}
    systems = [(n, s) for n, s, _ in jobs()]
    post_only, fixed, duplicates, undecided = [], {}, [], []
    for name, sys in systems:
        if verify(sys, sys.post)["status"] == "SAFE":
            post_only.append(name)
        if primary[name]["model"]["status"] == "INVALID":
            raw = samples[name].get("content", "")
            # One mechanical edit on a diagnostic copy. Keep the original score.
            corrected = re.sub(r"(?<![<>=!])=(?!=)", "==", raw)
            try:
                inv = proposal(sys, corrected)
            except (ValueError, TypeError, RecursionError):
                fixed[name] = "INVALID"
            else:
                fixed[name] = dict(model=verify(sys, inv)["status"],
                                   combined=search(sys, inv)["status"])
    for (n, a), (m, b) in combinations(systems, 2):
        if len(a.current) != len(b.current):
            continue
        rename = list(zip(b.current + b.nxt, a.current + a.nxt))
        differences = [z3.Xor(x, z3.substitute(y, *rename))
                       for x, y in zip((a.pre, a.trans, a.post), (b.pre, b.trans, b.post))]
        status = query(z3.Or(*differences), 5000).status
        if status == "unsat":
            duplicates.append((n, m))
        elif status != "sat":
            undecided.append((n, m))
    return dict(post_itself_inductive=post_only, equality_diagnostic=fixed,
                equivalent_by_position=duplicates, comparisons_inconclusive=undecided)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    print(json.dumps(audit(parser.parse_args().path), indent=2))
