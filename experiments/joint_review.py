"""Three offline schedules over frozen candidate pairs, with a per-program cap."""
from itertools import islice, zip_longest
import json

import z3

from experiments.adaptive_review import ROOT, read
from experiments.budget_cases import cases as prior
from experiments.joint_cases import cases, LIMIT
from experiments.literal_review import neighbors
from experiments.patch_review import eligible, trial
from proof_forge.frontend import parse
from proof_forge.synthesis import attempt


def alternate(*streams):
    for group in zip_longest(*streams):
        yield from (x for x in group if x is not None)


def plans(base, proposals, limit=LIMIT):
    def combine(b, p):
        return f"({b}) and ({p})"

    def change_proposal(p):
        for q in neighbors(p):
            yield "model", combine(base, q)

    def change_base(p):
        for b in neighbors(base):
            yield "both", combine(b, p)

    def basic():
        return (("base", b) for b in neighbors(base))

    def model():
        return alternate(*(change_proposal(p) for p in proposals))

    def unique(stream):
        seen = set()
        for kind, text in stream:
            if text not in seen:
                seen.add(text)
                yield kind, text

    both = alternate(*(change_base(p) for p in proposals))
    streams = dict(base=basic(), model=model(), joint=alternate(basic(), model(), both))
    return {name: list(islice(unique(stream), limit)) for name, stream in streams.items()}


def check(task, rank, text):
    try:
        report = attempt(parse(task.source), task.spec, text, rank, 1000).report
    except (SyntaxError, ValueError, RecursionError, z3.Z3Exception):
        return dict(status="INVALID")
    return dict(status=report.verdict, domain=report.domain.status,
                checks={k: c.status for k, c in report.checks.items()})


def review(task, index, archive):
    row = trial(task, index, archive=archive)
    data = dict(case=task.key, baseline=row["baseline"], eligible=row["eligible"])
    if not row["eligible"]:
        if row["baseline"] == "PROVED":
            seed = row["seed"]
            if check(task, seed["rank"], seed["invariant"])["status"] != "PROVED":
                raise ValueError("unverified baseline")
        return data
    seed = row["seed"]
    base, rank = seed["invariant"], seed["rank"]
    original = check(task, rank, base)
    if (not eligible(dict(status=row["baseline"], selected=seed))
            or original.get("checks") != seed["checks"] or original.get("domain") != "sat"
            or set(row["responses"]) != {"replace", "append"}):
        raise ValueError("baseline or responses changed")
    proposals = []
    data["initial"] = {}
    for mode in ("replace", "append"):
        arm = row["arms"][mode]
        result = arm.get("cross", arm) if mode == "replace" else arm
        data["initial"][mode] = result["status"]
        if "normalized" in arm:
            proposals.append(arm["normalized"])
    if "PROVED" in data["initial"].values():
        return data
    data["strategies"] = {}
    for name, schedule in plans(base, proposals).items():
        data["strategies"][name] = [
            dict(origin=kind, invariant=text, **check(task, rank, text)) for kind, text in schedule]
    return data


def suites():
    for label, programs, path in [("previous", prior, "local_edit_samples.jsonl"),
                                  ("new", cases, "joint_samples.jsonl")]:
        for i, (task, row) in enumerate(zip(programs(), read(ROOT / path), strict=True)):
            yield label, task, i, row


if __name__ == "__main__":
    for label, task, index, archive in suites():
        print(json.dumps(dict(group=label, **review(task, index, archive))), flush=True)
