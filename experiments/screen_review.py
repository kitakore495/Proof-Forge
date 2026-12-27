"""Offline comparison of direct and prefiltered verification on a common pool."""
import argparse
import json
from time import perf_counter_ns

import z3

from experiments.adaptive_review import ROOT, read
from experiments.joint_review import check, plans, suites
from experiments.patch_review import eligible, trial
from experiments.screen_cases import cases, BUDGET, POOL
from proof_forge.feedback import at
from proof_forge.frontend import parse
from proof_forge.prefilter import Filter
from proof_forge.synthesis import attempt


def programs():
    yield from suites()
    for i, (task, row) in enumerate(zip(cases(), read(ROOT / "screen_samples.jsonl"), strict=True)):
        yield "fresh", task, i, row


def witness_bank(initial, saved):
    bank = Filter(initial[0].model)
    records = []
    for index, a in enumerate(initial):
        for name, check_result in a.report.checks.items():
            if check_result.status != "sat":
                continue
            values = (saved[len(records)]["values"] if saved is not None
                      else check_result.assignment)
            bank.add(a.model, name, values)
            records.append(dict(source=index, obligation=name, values=values))
    if saved is not None and saved != records:
        raise ValueError("witness drift")
    return bank, records


def search(task, rank, pool, bank):
    sent = []
    skipped = []
    filtering = verification = 0
    start = perf_counter_ns()
    for position, (origin, text) in enumerate(pool, 1):
        if bank is not None:
            t = perf_counter_ns()
            hit = bank.reject(text)
            filtering += perf_counter_ns() - t
            if hit is not None:
                skipped.append(dict(position=position, witness=hit))
                continue
        t = perf_counter_ns()
        result = check(task, rank, text)
        verification += perf_counter_ns() - t
        sent.append(dict(position=position, origin=origin, **result))
        if result["status"] == "PROVED" or len(sent) == BUDGET:
            break
    elapsed = perf_counter_ns() - start
    return dict(sent=sent, skipped=skipped, proved=any(r["status"] == "PROVED" for r in sent),
                ns=dict(filter=filtering, verify=verification, total=elapsed))


def audit(task, rank, pool, skipped, records):
    """Independent full check plus exact assignment substitution after both arms."""
    for rejected in skipped:
        record = records[rejected["witness"]]
        name = record["obligation"]
        text = pool[rejected["position"]-1][1]
        a = attempt(parse(task.source), task.spec, text, rank, 1000)
        bad = z3.Not(a.model.obligations()[name])
        if (a.report.checks[name].status != "sat"
                or not z3.is_true(at(bad, record["values"]))):
            raise ValueError("unconfirmed rejection")
    return len(skipped)


def review(label, task, i, archive, frozen=None):
    start = perf_counter_ns()
    row = trial(task, i, archive=archive)
    data = dict(group=label, case=task.key, baseline=row["baseline"], witnesses=[])
    if frozen is not None and (frozen["case"], frozen["group"]) != (task.key, label):
        raise ValueError("case order drift")
    seed = row["seed"]
    base, rank = seed["invariant"], seed["rank"]
    fn = parse(task.source)
    original = attempt(fn, task.spec, base, rank, 1000)
    if not row["eligible"]:
        if original.report.verdict != "PROVED" or row["baseline"] != "PROVED":
            raise ValueError("unconfirmed baseline")
        return data
    if (not eligible(dict(status=row["baseline"], selected=seed))
            or {k: c.status for k, c in original.report.checks.items()} != seed["checks"]
            or set(row["responses"]) != {"replace", "append"}):
        raise ValueError("baseline drift")
    proposals = [row["arms"][k]["normalized"] for k in ("replace", "append")
                 if "normalized" in row["arms"][k]]
    initial = [original] + [attempt(fn, task.spec, f"({base}) and ({p})", rank, 1000)
                            for p in proposals]
    data["first"] = [a.report.verdict for a in initial[1:]]
    if "PROVED" in data["first"]:
        return data
    t = perf_counter_ns()
    data["shared_ns"] = t - start
    pool = plans(base, proposals, POOL)["joint"]
    data["enumerate_ns"] = perf_counter_ns() - t
    data["pool"] = pool
    t = perf_counter_ns()
    bank, records = witness_bank(initial, None if frozen is None else frozen["witnesses"])
    data["bank_ns"] = perf_counter_ns() - t
    data["witnesses"] = records
    order = ("direct", "screen") if i % 2 == 0 else ("screen", "direct")
    for arm in order:
        data[arm] = search(task, rank, pool, bank if arm == "screen" else None)
    t = perf_counter_ns()
    data["audited"] = audit(task, rank, pool, data["screen"]["skipped"], records)
    data["audit_ns"] = perf_counter_ns() - t
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--collect", action="store_true",
                        help="obtain fresh solver assignments instead of the frozen ones")
    args = parser.parse_args()
    jobs = list(programs())
    saved = [None]*len(jobs) if args.collect else read(ROOT / "screen_witnesses.jsonl")
    for job, witnesses in zip(jobs, saved, strict=True):
        print(json.dumps(review(*job, witnesses)), flush=True)
