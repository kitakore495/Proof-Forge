"""Offline comparison of re-grounded samples against cold composition."""
import hashlib
import json
from statistics import median
from time import perf_counter

from experiments.conflict_review import ANSWERS, CASES, ROOT, projected, requests, rows, tasks
from experiments.patch_review import trial
from experiments.screen_review import programs
from proof_forge.composition import compose, replay_bound, replay_minimum
from proof_forge.frontend import parse
from proof_forge.synthesis import attempt
from proof_forge.vocabulary import vocabulary


def pilot():
    for extra, path in [(False, ANSWERS), (True, ROOT / "conflict_followup.jsonl")]:
        answers = iter(rows(path))
        for i, (t, row) in enumerate(zip(tasks(), rows(CASES), strict=True)):
            if "trace" not in row:
                continue
            for arm, text, seed in requests(t, row, i, extra):
                obj = next(answers)
                answer = obj["answer"]
                if ((t.key, arm) != (obj["key"], obj["arm"])
                        or hashlib.sha256(text.encode()).hexdigest() != answer["prompt_hash"]):
                    raise ValueError("answer mismatch")
                fn = parse(t.source)
                pool = vocabulary(fn, seed, [("projection", projected(fn, t.spec)),
                                             ("model", answer["condition"])])
                yield "pilot", t, arm, seed, row["trace"], pool
        if list(answers):
            raise ValueError("unexpected records")


def history():
    # Use the replacement response first. Retain only exhausted searches
    # where the append response really introduces additional predicates.
    for _, task, index, archive in programs():
        if not archive["eligible"]:
            continue
        row = trial(task, index, archive=archive)
        fn = parse(task.source)
        s = row["seed"]
        seed = attempt(fn, task.spec, s["invariant"], s["rank"], 1000)
        props = [(m, row["arms"][m]["normalized"]) for m in ("replace", "append")
                 if "normalized" in row["arms"][m]]
        old = vocabulary(fn, seed, [p for p in props if p[0] == "replace"])
        pool = vocabulary(fn, seed, props)
        if len(old) == len(pool):
            continue
        _, trace = compose(fn, task.spec, seed, old, lambda: 1000)
        if trace["outcome"] == "exhausted" and "conflict" in trace:
            yield "history", task, "append", seed, trace, pool


def compare(group, t, arm, seed, old, pool):
    fn = parse(t.source)
    if pool[:len(old["pool"])] != old["pool"] or (seed.invariant, seed.rank) != (
            old["base"], old["rank"]):
        raise ValueError("incompatible extension")
    replay_bound(fn, t.spec, old, len(old["pool"]), 1000)
    samples = old["samples"]
    options = {"cold": [], "core": [samples[i] for i in old["conflict"]["indices"]],
               "all": samples}
    runs = {k: [] for k in options}
    keys = list(options)
    for i in range(3):
        for mode in keys[i:] + keys[:i]:
            start = perf_counter()
            proof, log = compose(fn, t.spec, seed, pool, lambda: 1000, reuse=options[mode])
            ms = (perf_counter() - start) * 1000
            if proof:
                checked = replay_minimum(fn, t.spec, log, 1000)
                if checked.report.verdict != "PROVED" or proof.text != checked.text:
                    raise ValueError("unconfirmed proof")
            elif log["outcome"] == "exhausted":
                replay_bound(fn, t.spec, log, len(pool), 1000)
            runs[mode].append(dict(ms=round(ms, 3), attempts=log["rounds"]-1,
                                   outcome=log["outcome"], size=len(log.get("chosen", []))))
    results = {(r["outcome"], r["size"]) for values in runs.values() for r in values}
    if len(results) != 1:
        raise ValueError(f"divergence on {t.key}: {results}")
    return dict(group=group, key=t.key, arm=arm, outcome=results.pop()[0], runs=runs,
                reused={k: len(v) for k, v in options.items()},
                medians={k: {m: median(r[m] for r in v) for m in ("attempts", "ms")}
                         for k, v in runs.items()})


if __name__ == "__main__":
    for suite in (pilot, history):
        for job in suite():
            print(json.dumps(compare(*job)), flush=True)
