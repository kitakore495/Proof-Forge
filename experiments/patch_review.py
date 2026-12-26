"""Pilot: replace an invariant or conjoin one new fact. Offline by default."""
import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path
from time import monotonic

import z3

from experiments.leetcode_ablation import expand, strengthenings
from experiments.leetcode_review import run
from experiments.patch_cases import cases
from proof_forge import provider
from proof_forge.core import verify
from proof_forge.frontend import parse
from proof_forge.synthesis import attempt


def fingerprint(t):
    return hashlib.sha256((t.source + "\0" + t.spec).encode()).hexdigest()


def eligible(result):
    seed = result.get("selected") or {}
    return (result["status"] == "UNKNOWN" and not result.get("timeout")
            and seed.get("domain") == "sat" and seed.get("checks") == {
                "init": "unsat", "preserve": "unsat", "exit": "sat",
                "lower_bound": "unsat", "decrease": "unsat"})


def prompt(t, seed, mode):
    request = ("Replace the current invariant completely. Include every necessary fact."
               if mode == "replace" else
               "Keep the current invariant. Give only additional facts to conjoin with it.")
    return (request + ' Return JSON only: {"condition":"..."}. '
            "Use loop-head names and old_ arguments, Python integer comparisons, and/or/not, "
            "+, -, constant multiplication, // and % by positive integer literals. "
            "No calls, conditional expressions or chained comparisons. The rank is fixed. "
            "Local failed obligations may describe unreachable states.\n" +
            t.source + "\n" + t.spec + "\n" +
            json.dumps({k: seed[k] for k in ("invariant", "rank", "failures")}, sort_keys=True))


def ask(text, key):
    start = monotonic()
    data = {"prompt_hash": hashlib.sha256(text.encode()).hexdigest()}
    try:
        answer = provider.request(text, key, timeout=40)
        data.update(model=answer["model"], usage=answer.get("usage"))
        obj = json.loads(answer["content"])
        if (not isinstance(obj, dict) or set(obj) != {"condition"}
                or type(obj["condition"]) is not str or not 0 < len(obj["condition"]) <= 2048):
            raise ValueError
        data.update(obj)
    except (ValueError, OSError, LookupError, RecursionError, TypeError) as err:
        data["error"] = type(err).__name__
    data["ms"] = round((monotonic()-start)*1000)
    return data


def judge(model):
    report = verify(model, 1000)
    return dict(status=report.verdict, checks={k: c.status for k, c in report.checks.items()})


def evaluate(t, seed, responses):
    fn = parse(t.source)
    base = attempt(fn, t.spec, seed["invariant"], seed["rank"], 1000).model
    floor, offsets = strengthenings(base)
    symbolic = replace(base, invariant=z3.And(base.invariant, floor, *offsets))
    arms = {"symbolic": judge(symbolic)}
    for mode in ("replace", "append"):
        answer = responses[mode]
        if "condition" not in answer:
            arms[mode] = dict(status="NO_PROPOSAL")
            continue
        try:
            condition = expand(answer["condition"])
            proposed = attempt(fn, t.spec, condition, seed["rank"], 1000).model
        except (ValueError, SyntaxError, RecursionError, z3.Z3Exception):
            arms[mode] = dict(status="INVALID")
            continue
        merged = replace(base, invariant=z3.And(base.invariant, proposed.invariant))
        primary, cross = (merged, proposed) if mode == "append" else (proposed, merged)
        arms[mode] = dict(**judge(primary), cross=judge(cross), normalized=condition)
    return arms


def trial(t, index, key=None, archive=None):
    row = dict(key=t.key, fingerprint=fingerprint(t), group=t.group)
    if archive is None:
        result = run(t)
        row.update(baseline=result["status"], eligible=eligible(result),
                   seed=result.get("selected"))
        if not row["eligible"]:
            return row
        if not key:
            return row
        order = ["replace", "append"] if index % 2 == 0 else ["append", "replace"]
        row["responses"] = {m: ask(prompt(t, row["seed"], m), key) for m in order}
    else:
        if archive["key"] != t.key or archive["fingerprint"] != fingerprint(t):
            raise ValueError("case drift")
        row.update({k: archive[k] for k in ("baseline", "eligible", "seed")})
        if not row["eligible"]:
            return row
        row["responses"] = archive["responses"]
        for mode, data in row["responses"].items():
            text = prompt(t, row["seed"], mode)
            if hashlib.sha256(text.encode()).hexdigest() != data["prompt_hash"]:
                raise ValueError("prompt drift")
    row["arms"] = evaluate(t, row["seed"], row["responses"])
    return row


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--deepseek", action="store_true")
    options.add_argument("--replay", type=Path)
    args = parser.parse_args()
    key = provider.configured_key() if args.deepseek else None
    if args.deepseek and not key:
        parser.error("missing provider key")
    suite = list(cases())
    rows = ([json.loads(line) for line in args.replay.read_text(encoding="utf-8-sig").splitlines()]
            if args.replay else [None]*len(suite))
    for i, (t, saved) in enumerate(zip(suite, rows, strict=True)):
        print(json.dumps(trial(t, i, key, saved), ensure_ascii=False), flush=True)
