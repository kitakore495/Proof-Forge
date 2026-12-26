"""Recompute primary results and report the post-hoc stride heuristic separately."""
import argparse
import json
from pathlib import Path

from .exit_study import ARMS, TASKS, replay
from .paired import attach, contracts
from proof_forge.frontend import parse
from proof_forge.stride import repair


def report(path):
    rows = replay(path)
    samples = [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]
    seeds = {r["case"]: r["content"] for r in samples if r["arm"] == "seed" and "content" in r}
    initial_pass = [r["case"] for r in rows if r["seed"]["status"] == "PASS"]
    pool = [r for r in rows if r["repairs"]]
    arms = {}
    for arm in ("seed", *ARMS, "template"):
        group = [s for s in samples if s["arm"] == arm]
        passed = initial_pass if arm == "seed" else [
            r["case"] for r in pool if r["repairs"][arm]["status"] == "PASS"]
        arms[arm] = dict(passed=passed, calls=len(group),
                         tokens=sum((s.get("usage") or {}).get("total_tokens", 0) for s in group),
                         generation_ms=round(sum(s["generation_ms"] for s in group), 2))
    posthoc = {}
    for row in pool:
        name = row["case"]
        _, *task = TASKS[name]
        spec = attach(contracts(task)[0], seeds[name])
        clause, _ = repair(parse(task[0]), spec)
        posthoc[name] = clause
    return dict(total=len(rows), eligible=[r["case"] for r in pool],
                frozen=arms, exploratory_stride=posthoc)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("responses", type=Path)
    print(json.dumps(report(parser.parse_args().responses), indent=2))
