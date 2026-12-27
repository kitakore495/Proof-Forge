"""Paired second attempts on frozen failures. Offline unless explicitly requested."""
import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path

import z3

from experiments.leetcode_ablation import expand
from experiments.patch_review import ask, judge
from experiments.transfer_cases import cases
from experiments.transfer_review import evaluate, prompt, MODES
from experiments.transfer_summary import read
from proof_forge.frontend import parse
from proof_forge.refinement import diagnose
from proof_forge.synthesis import attempt

ROOT = Path(__file__).parent
ARMS = ("retry", "diagnosis")


def merged(task, seed, text):
    fn = parse(task.source)
    base = attempt(fn, task.spec, seed["invariant"], seed["rank"], 1000).model
    candidate = attempt(fn, task.spec, expand(text), seed["rank"], 1000).model
    return replace(base, invariant=z3.And(base.invariant, candidate.invariant))


def score(task, seed, answer):
    if "condition" not in answer:
        return {"status": "NO_PROPOSAL"}
    try:
        model = merged(task, seed, answer["condition"])
    except (SyntaxError, ValueError, RecursionError, z3.Z3Exception, TypeError):
        return {"status": "INVALID"}
    return judge(model)


def failures():
    for i, (task, original) in enumerate(zip(cases(), read(ROOT / "transfer_samples.jsonl"),
                                              strict=True)):
        row = evaluate(task, original, i)
        for mode in MODES:
            checks = row.get("scores", {}).get(mode, {}).get("merged", {})
            if checks.get("status") == "UNKNOWN" and "sat" in checks["checks"].values():
                yield task, row, mode


def trial(task, row, mode, index, saved=None, key=None):
    seed = row["seed"]
    previous = row["answers"][mode]["condition"]
    model = merged(task, seed, previous)
    witness = diagnose(model, saved["witness"] if saved is not None else None)
    if witness is None:
        raise ValueError("failed candidate no longer has a witness")
    result = dict(case=task.key, mode=mode, witness=witness, symbolic=row["symbolic"]["status"],
                  order=list(ARMS if index % 2 == 0 else reversed(ARMS)))
    if saved is not None and any(saved[k] != v for k, v in result.items()):
        raise ValueError("trial changed")
    common = (prompt(task, seed, row["evidence"], mode) +
              "\nPrevious failed candidate: " + json.dumps(previous) +
              "\nReplace that candidate. The original local invariant will be conjoined "
              "automatically. Return one corrected condition.")
    if saved is None and key is None:
        return result
    result["answers"] = {}
    result["scores"] = {}
    for arm in result["order"]:
        text = common
        if arm == "diagnosis":
            text += "\nLocal violation (reachability unknown): " + json.dumps(
                witness["event"], sort_keys=True)
        answer = saved["answers"][arm] if saved is not None else ask(text, key)
        if hashlib.sha256(text.encode()).hexdigest() != answer["prompt_hash"]:
            raise ValueError("prompt drift")
        result["answers"][arm] = answer
        result["scores"][arm] = score(task, seed, answer)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--deepseek", action="store_true")
    group.add_argument("--screen", action="store_true")
    args = parser.parse_args()
    key = None
    if args.deepseek:
        from proof_forge.provider import configured_key
        key = configured_key()
        if not key:
            parser.error("missing provider key")
    work = list(failures())
    archive = ([None] * len(work) if args.screen or args.deepseek
               else read(ROOT / "adaptive_samples.jsonl"))
    for i, (job, saved) in enumerate(zip(work, archive, strict=True)):
        print(json.dumps(trial(*job, i, saved, key)), flush=True)
