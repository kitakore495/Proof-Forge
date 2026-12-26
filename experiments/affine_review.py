"""Development-set reanalysis. No new calls or new held-out claims."""
import argparse
import json
from pathlib import Path

from .public_inv import evaluate, jobs
from proof_forge.invtrack import proposal, search

SAMPLES = Path(__file__).with_name("inv_samples.jsonl")


def review():
    old = {r["case"]: r for r in evaluate(SAMPLES)}
    samples = {r["case"]: r for r in map(json.loads, SAMPLES.read_text(encoding="utf8").splitlines())}
    rows = {}
    for name, system, _ in jobs():
        previous = old[name]
        extra = None if previous["fallback"] else proposal(system, samples[name]["content"])
        strengthened = search(system, affine=True)
        joint = search(system, extra, affine=True) if extra is not None else strengthened.copy()
        rows[name] = dict(previous=previous, affine=strengthened, combined=joint)
    return rows


def summary(rows):
    groups = {arm: {k for k, row in rows.items() if row["previous"][arm]["status"] == "SAFE"}
              for arm in ("symbolic", "model", "combined")}
    new = {k for k, row in rows.items() if row["affine"]["status"] == "SAFE"}
    joint = {k for k, row in rows.items() if row["combined"]["status"] == "SAFE"}
    union = new | groups["model"]
    return dict(total=len(rows), previous={k: len(v) for k, v in groups.items()},
                affine=len(new), combined=len(joint), union=len(union),
                gained=sorted(new - groups["symbolic"]), lost=sorted(groups["symbolic"] - new),
                model_only=sorted(groups["model"] - new), joint_gain=sorted(joint - union),
                joint_loss=sorted(union - joint), unresolved=sorted(set(rows) - joint))


def python_review():
    """Replay the A contracts of the twelve v3.8 development tasks without proof hints."""
    from .exit_tasks import TASKS
    from .paired import contracts
    from proof_forge.frontend import parse
    from proof_forge.synthesis import infer

    results = {}
    for name, (_, *task) in TASKS.items():
        fn, spec = parse(task[0]), contracts(task)[0]
        for mode in ("base", "balance", "affine"):
            trial, log = infer(fn, spec, balance=mode == "balance", affine=mode == "affine")
            results.setdefault(name, {})[mode] = dict(
                verdict=trial.report.verdict, invariant=trial.invariant, rank=trial.rank,
                checks={k: v.status for k, v in trial.report.checks.items()}, log=log)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    view = parser.add_mutually_exclusive_group()
    view.add_argument("--details", action="store_true")
    view.add_argument("--case")
    view.add_argument("--python", action="store_true")
    args = parser.parse_args()
    if args.python:
        print(json.dumps(python_review(), indent=2))
        raise SystemExit(0)
    rows = review()
    if args.case and args.case not in rows:
        parser.error("unknown case")
    result = rows[args.case] if args.case else rows if args.details else summary(rows)
    print(json.dumps(result, indent=2))
