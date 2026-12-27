"""Freeze -> collect once -> offline replay. Only collect contacts a provider."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import tomllib

from experiments.conflict_cases import tasks
from experiments.patch_review import ask, prompt
from proof_forge import provider
from proof_forge.composition import Space, compose, observations, replay_bound, replay_minimum
from proof_forge.frontend import parse
from proof_forge.pipeline import analyze
from proof_forge.recheck import identity
from proof_forge.synthesis import attempt
from proof_forge.vocabulary import vocabulary

ROOT = Path(__file__).parent
CASES = ROOT / "conflict_inputs.jsonl"
ANSWERS = ROOT / "conflict_answers.jsonl"


def projected(fn, spec):
    # Experimental overstrong probe for loops immediately followed by return.
    if fn.result.op != "var":
        raise ValueError("pilot requires a variable return")
    post = ast.parse(tomllib.loads(spec)["contract"]["ensures"], mode="eval")
    for node in ast.walk(post):
        if isinstance(node, ast.Name) and node.id == "result":
            node.id = fn.result.value
    return ast.unparse(post)


def freeze(t):
    data = analyze(t.source, t.spec, bound=0)
    row = dict(key=t.key, identity=identity(t.source, t.spec), local=data["status"])
    if data["status"] == "PROVED":
        return row
    first = data["composition"]
    fn = parse(t.source)
    base = attempt(fn, t.spec, first["base"], first["rank"], 1000)
    pool = vocabulary(fn, base, [("projection", projected(fn, t.spec))])
    _, trace = compose(fn, t.spec, base, pool, lambda: 1000)
    return dict(row, first=first, trace=trace)


def requests(t, row, index, followup=False):
    if row["key"] != t.key or row["identity"] != identity(t.source, t.spec):
        raise ValueError("program drift")
    fn = parse(t.source)
    if "trace" not in row:
        if analyze(t.source, t.spec, bound=0)["status"] != "PROVED":
            raise ValueError("baseline drift")
        return
    trace = row["trace"]
    seed = attempt(fn, t.spec, trace["base"], trace["rank"], 1000)
    for item, extra in [(row["first"], []), (trace, [("projection", projected(fn, t.spec))])]:
        if (item["pool"] != vocabulary(fn, seed, extra)
                or (item["base"], item["rank"]) != (seed.invariant, seed.rank)):
            raise ValueError("pool drift")
        replay_bound(fn, t.spec, item, len(item["pool"]), 1000)
    core = trace["conflict"]["indices"]
    if len(core) < 2 or trace["samples"][0]["obligation"] != "exit" or 0 not in core:
        raise ValueError("no paired conflict")
    arms = ["single", "core"]
    if index % 2:
        arms.reverse()
    if followup:
        arms = ["all"] if len(trace["samples"]) > len(core) else []
    for arm in arms:
        ids = {"single": [0], "core": core, "all": range(len(trace["samples"]))}[arm]
        text = prompt(t, dict(invariant=seed.invariant, rank=seed.rank,
                              failures=observations(seed.model, trace, ids)), "append")
        text += ("\nNo subset of these candidate facts suffices. Propose missing facts. "
                 "Include initial states, exclude bad exits and preserve admitted states.\n"
                 + json.dumps([f["text"] for f in trace["pool"]]))
        yield arm, text, seed


def score(t, seed, trace, answer):
    if "condition" not in answer:
        return "NO_PROPOSAL", "-", "-"
    fn = parse(t.source)
    try:
        pool = vocabulary(fn, seed, [("projection", projected(fn, t.spec)),
                                     ("model", answer["condition"])])
    except (ValueError, SyntaxError, RecursionError):
        return "INVALID", "-", "-"
    # Old cuts evaluated again with extra selectors, before any new VC.
    if pool[:len(trace["pool"])] != trace["pool"]:
        raise ValueError("old selectors were reordered")
    def compatible(indices):
        space = Space(seed.model, pool)
        for i in indices:
            space.learn(trace["samples"][i])
        return space.select(len(pool), 1000)[0]
    partial = compatible(trace["conflict"]["indices"])
    full = compatible(range(len(trace["samples"])))
    proof, log = compose(fn, t.spec, seed, pool, lambda: 1000)
    if proof:
        if replay_minimum(fn, t.spec, log, 1000).report.verdict != "PROVED":
            raise ValueError("failed recheck")
        if "unsat" in (partial, full):
            raise ValueError("proof contradicts archived state")
        return "PROVED", partial, full
    return log["outcome"], partial, full


def rows(path):
    return [json.loads(s) for s in path.read_text(encoding="utf-8-sig").splitlines()]


def run(collect, followup=False):
    path = ROOT / "conflict_followup.jsonl" if followup else ANSWERS
    answers = iter([] if collect else rows(path))
    key = provider.configured_key() if collect else None
    if collect and not key:
        raise ValueError("missing key")
    for i, (t, row) in enumerate(zip(tasks(), rows(CASES), strict=True)):
        for arm, text, seed in requests(t, row, i, followup):
            if collect:
                record = dict(key=t.key, arm=arm, answer=ask(text, key))
            else:
                record = next(answers)
            answer = record["answer"]
            if ((record["key"], record["arm"]) != (t.key, arm)
                    or answer["prompt_hash"] != hashlib.sha256(text.encode()).hexdigest()):
                raise ValueError("prompt drift")
            if collect:
                print(json.dumps(record), flush=True)
            else:
                print(t.key, arm, score(t, seed, row["trace"], answer), answer["ms"])
    if list(answers):
        raise ValueError("unexpected records")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["freeze", "collect", "collect-all", "replay"])
    mode = parser.parse_args().mode
    if mode == "freeze":
        for task in tasks():
            print(json.dumps(freeze(task)), flush=True)
    else:
        run(mode != "replay", mode == "collect-all")
        if mode == "replay":
            run(False, True)
