"""Revisit previously seen archives. Static-only probe; never run submissions."""
import argparse
import ast
import gzip
import json
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from experiments import external_review as he, mbpp_review as mb
from proof_forge import nested, position_replay


def files(path, digest):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError("unexpected archive")
    return raw


def samples(human, mbpp):
    for line in gzip.decompress(files(human, he.DIGEST)).splitlines():
        row = json.loads(line)
        yield row["task_id"], he.normalize(row)
    for row in json.loads(files(mbpp, mb.DIGEST)):
        yield "MBPP/" + str(row["task_id"]), mb.screen(row["code"])[1]


ZERO = '[positions]\nwhen="left + right == 0"\nresult="exists"'
MAP = """def complement(xs):
    seen = {}
    for t, x in enumerate(xs):
        if -x in seen:
            return True
        seen[x] = t
    return False
"""


def review(key, src):
    if not src:
        return dict(key=key, status="module")
    if sum(isinstance(n, ast.For) for n in ast.walk(ast.parse(src))) != 2:
        return dict(key=key, status="other")
    for kind in ("exists", "none", "pair"):
        try:
            nested.parse(src, ZERO.replace("exists", kind))
        except (ValueError, SyntaxError):
            continue
        if key == "HumanEval/43":
            from proof_forge.positions import analyze
            with patch.object(position_replay, "refute", side_effect=AssertionError):
                return dict(key=key, status=analyze(src, ZERO, 0)["status"],
                            alternative=analyze(MAP, ZERO, 0)["status"])
        return dict(key=key, status="unmapped")
    return dict(key=key, status="unsupported_shape")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("human", type=Path)
    parser.add_argument("mbpp", type=Path)
    args = parser.parse_args()
    for key, src in samples(args.human, args.mbpp):
        print(json.dumps(review(key, src)))
