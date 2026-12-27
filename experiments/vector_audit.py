"""Three frozen scans with separate negative controls."""
from dataclasses import replace
import json

from experiments.count_suite import cases
from experiments.leetcode_review import audit


def controls():
    sign, residue, overlap = cases()
    yield replace(sign, source=sign.source.replace("max", "min"), variant="bug")
    yield replace(residue, source=residue.source.replace("!= 0", "== 1"), variant="bug")
    yield replace(overlap, source=overlap.source.replace("if i", "elif i"), variant="bug")


if __name__ == "__main__":
    for task in (*cases(), *controls()):
        print(json.dumps(audit(task)), flush=True)
