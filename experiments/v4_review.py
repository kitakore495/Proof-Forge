"""Offline v4 evaluation. No provider access or hidden per-task heuristics."""
import argparse
import json
from pathlib import Path

from experiments import branch_audit, interval_review, vector_audit
from experiments.leetcode_review import run
from experiments.v4_cases import bugs, examples, fresh
from proof_forge.check_cli import bounded
from proof_forge.recheck import identity


def samples():
    path = Path(__file__).with_name("v4_samples.jsonl")
    rows = [json.loads(s) for s in path.read_text(encoding="utf-8-sig").splitlines()]
    registry = {r["key"]: r for r in rows}
    tasks = {t.key: t for t in fresh()}
    if len(registry) != len(rows) or any(
            key not in tasks or identity(tasks[key].source, tasks[key].spec) != r["identity"]
            for key, r in registry.items()):
        raise ValueError("sample drift")
    return registry


def evaluate(t, group, candidate=None, classic=False):
    r = run(t, candidate=candidate, classic=classic)
    out = dict(key=t.key, group=group, status=r["status"],
               identity=identity(t.source, t.spec), mode="classic" if classic else "v4",
               offline_candidate=candidate is not None, result=r)
    if r["status"] == "PROVED" or (r["status"] == "UNKNOWN" and not r.get("timeout")
                                   and r.get("composition", {}).get("outcome") == "exhausted"):
        out["replay"] = bounded(dict(source=t.source, spec=t.spec, bound=0,
                                     budget_ms=15000, deepseek=False, candidates=None,
                                     recheck=json.dumps(r)))
        if out["replay"]["status"] != r["status"] or not out["replay"].get("rechecked"):
            raise RuntimeError(f"unconfirmed proof: {t.key} {out['replay']}")
    if t.variant == "bug" and r["status"] == "PROVED":
        raise RuntimeError(f"false proof: {t.key}")
    return out


def suites(mode):
    if mode == "regression":
        yield "fixed", interval_review.programs()
        yield "interval", interval_review.controls()
        for name, suite in [("counts", vector_audit), ("branches", branch_audit)]:
            yield name, [*suite.cases(), *suite.controls()]
    else:
        yield "development", examples()
        yield "fresh", fresh()
        yield "broken", bugs()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["regression", "classic", "current"])
    mode = parser.parse_args().mode
    proposals = samples()
    for group, tasks in suites(mode):
        for t in tasks:
            row = evaluate(t, group, classic=mode == "classic")
            print(json.dumps(row), flush=True)
            if mode == "current" and t.key in proposals and row["status"] == "UNKNOWN":
                print(json.dumps(evaluate(t, group, proposals[t.key]["proposal"])), flush=True)
