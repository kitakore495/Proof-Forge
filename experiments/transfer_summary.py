"""Offline table of paired outcomes; local exclusion is not a proof."""
import json
from pathlib import Path

import z3

from experiments.leetcode_ablation import expand
from experiments.transfer_cases import cases
from experiments.transfer_review import evaluate, MODES
from experiments.patch_review import trial
from proof_forge.feedback import at
from proof_forge.frontend import parse
from proof_forge.synthesis import attempt


def read(path):
    return [json.loads(s) for s in path.read_text(encoding="utf-8-sig").splitlines()]


def summarize(t, evidence, repeat, index):
    a = evaluate(t, evidence, index)
    b = trial(t, index, archive=repeat)
    if a["seed"] != b["seed"] or a["eligible"] != b["eligible"]:
        raise ValueError("different baselines")
    data = dict(case=t.key, family=t.family, baseline=a["baseline"])
    if not a["eligible"] or "scores" not in a:
        return data
    data["symbolic"] = a["symbolic"]["status"]
    data["transfer"] = {}
    for mode in MODES:
        score = a["scores"][mode]
        if "error" in score:
            data["transfer"][mode] = score
            continue
        inv = expand(a["answers"][mode]["condition"])
        model = attempt(parse(t.source), t.spec, inv, a["seed"]["rank"], 1000).model
        bad = a["evidence"]["bad"]
        good = a["evidence"]["pair"]

        def accepts(point):
            return z3.is_true(at(model.invariant, {**point["inputs"], **point["exit"]}))

        data["transfer"][mode] = dict(accepts_good=accepts(good), excludes_bad=not accepts(bad),
                                      alone=score["alone"]["status"], merged=score["merged"]["status"])
    data["repeat"] = {}
    for arm in ("replace", "append"):
        score = b["arms"][arm]
        primary = score["status"]
        cross = score.get("cross", {}).get("status", primary)
        alone, merged = (primary, cross) if arm == "replace" else (cross, primary)
        data["repeat"][arm] = dict(alone=alone, merged=merged)
    return data


if __name__ == "__main__":
    root = Path(__file__).parent
    rows = read(root / "transfer_samples.jsonl")
    repeats = read(root / "repeat_samples.jsonl")
    for i, (task, a, b) in enumerate(zip(cases(), rows, repeats, strict=True)):
        print(json.dumps(summarize(task, a, b, i)))
