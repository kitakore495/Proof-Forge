"""Exploratory any-origin analysis, separate from the frozen primary score."""
import argparse
import csv
import sys
from pathlib import Path

from .holdout import ARMS, TASKS, evaluate
from .paired import contracts
from proof_forge.frontend import parse
from proof_forge.synthesis import attempt


def origins(arm):
    if arm["status"] not in ("BOTH_TRANSFER", "HINT_GAP", "NEITHER_PROVES"):
        return None
    return "".join(side for side in "AB" if all(
        arm["matrix"][side][target]["verdict"] == "PROVED" for target in "AB"))


def summary(row):
    arms = row["arms"]
    model = origins(arms["model"])
    symbolic = [m for m in ARMS if origins(arms[m])]
    return dict(case=row["case"], primary=row["category"], model=arms["model"]["status"],
                model_origins=model if model is not None else "UNRESOLVED",
                symbolic_any=" ".join(symbolic))


def save_transfer(row, path):
    """Export a uniquely successful model hint against the opposite contract."""
    arm = row["arms"]["model"]
    source = origins(arm)
    if arm["status"] != "HINT_GAP" or source not in ("A", "B"):
        raise ValueError("need a unique transferable model proposal")
    task = TASKS[row["case"]]
    target = contracts(task)[1 if source == "A" else 0]
    hint = arm["hints"][source]
    trial = attempt(parse(task[0]), target, hint["invariant"], hint["rank"], 5000)
    if trial.report.verdict != "PROVED":
        raise ValueError("fresh verification failed")
    with path.open("x", encoding="utf8") as out:
        out.write(trial.text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("responses", type=Path)
    parser.add_argument("--save", type=Path, help="new directory for verified transfers")
    args = parser.parse_args()
    rows = list(evaluate(args.responses))
    if args.save:
        args.save.mkdir()
    writer = csv.DictWriter(sys.stdout, fieldnames=list(summary(rows[0])), lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow(summary(row))
        if args.save and row["statuses"]["model"] == "HINT_GAP":
            save_transfer(row, args.save / (row["case"] + ".toml"))
