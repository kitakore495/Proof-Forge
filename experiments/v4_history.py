"""Post-hoc analysis of fixed historical seeds. No new model calls or resampling."""
import json

from experiments.screen_review import programs
from experiments.patch_review import trial
from proof_forge.composition import compose, replay_minimum
from proof_forge.frontend import parse
from proof_forge.synthesis import attempt
from proof_forge.vocabulary import vocabulary


def replay(group, task, i, archive):
    row = trial(task, i, archive=archive)
    result = dict(case=task.key, group=group, eligible=row["eligible"])
    if not row["eligible"]:
        return result
    fn = parse(task.source)
    s = row["seed"]
    seed = attempt(fn, task.spec, s["invariant"], s["rank"], 1000)
    responses = [(k, row["arms"][k]["normalized"]) for k in ("replace", "append")
                 if "normalized" in row["arms"][k]]
    result["whole"] = any(row["arms"][k]["status"] == "PROVED"
                          if k == "append" else row["arms"][k]["cross"]["status"] == "PROVED"
                          for k, _ in responses)
    for name, hints, symbolic in [("local", [], True), ("model", responses, False),
                                  ("union", responses, True)]:
        pool = vocabulary(fn, seed, hints, symbolic=symbolic)
        solved, trace = compose(fn, task.spec, seed, pool, lambda: 1000)
        result[name] = dict(status=trace["outcome"], size=len(pool),
                            chosen=[pool[j] for j in trace.get("chosen", [])])
        if solved and replay_minimum(fn, task.spec, trace, 1000).report.verdict != "PROVED":
            raise RuntimeError("replay failed")
    return result


if __name__ == "__main__":
    for job in programs():
        print(json.dumps(replay(*job)), flush=True)
