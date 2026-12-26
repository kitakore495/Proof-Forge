"""Paired exit-only repair. Freeze the seed, then independently score each arm."""
import argparse
import json
import os
import random
from pathlib import Path
from time import perf_counter

import z3

from .exit_tasks import TASKS
from .paired import attach, contracts, digest, prompt, request
from proof_forge.crosscheck import gate
from proof_forge.frontend import parse
from proof_forge.strengthen import eligible, extend, initial, template_repair
from proof_forge.symbolic import read_spec

ARMS = ("retry", "rewrite", "add", "witness")
TEMP = 0.6


def prepare():
    tasks = {}
    for name, (family, *task) in TASKS.items():
        fn = parse(task[0])
        specs = contracts(task)
        status, _ = gate(fn, [read_spec(s, False)["contract"] for s in specs], 5000)
        if status != "EQUIVALENT":
            raise ValueError((name, status))
        tasks[name] = family, fn, task[0], specs
    return tasks


def checked_witness(seed, values):
    # Solver versions can pick different states. Validate the archived one.
    bad = z3.Not(seed.model.obligations()["exit"])
    symbols = z3.z3util.get_vars(bad)
    if set(values) != {s.decl().name() for s in symbols} or any(
            type(v) is not int for v in values.values()):
        raise ValueError("wrong witness variables")
    pairs = [(s, z3.IntVal(values[s.decl().name()])) for s in symbols]
    if not z3.is_true(z3.simplify(z3.substitute(bad, *pairs))):
        raise ValueError("not an exit countermodel")
    return json.dumps(values, sort_keys=True)


def message(arm, source, specs, seed, values):
    if arm in ("seed", "retry", "rewrite"):
        return prompt(source, specs[int(arm == "rewrite")])
    text = ("Only the exit obligation failed. Keep the invariant and rank below. "
            "Return only JSON with one extra Boolean conjunct, e.g. "
            '{"clause":"x >= 0"}. It must hold initially, be preserved together '
            "with the given invariant and imply the goal on exit. Use Python "
            "and/or/not, single comparisons, +, -, constant multiplication, "
            "// and % by positive literals. No calls.\n" + source + specs[0]
            + "\nInvariant: " + seed.invariant + "\nRank: " + seed.rank)
    if arm == "witness":
        text += "\nExit countermodel (possibly unreachable): " + checked_witness(seed, values)
    return text


def assess(fn, spec, row, arm):
    if "error" in row:
        return {"status": "REQUEST_ERROR"}, None
    try:
        if arm in ("add", "witness"):
            obj = json.loads(row["content"])
            if not isinstance(obj, dict) or set(obj) != {"clause"}:
                raise ValueError("expected one clause")
            trial = extend(fn, spec, obj["clause"])
        else:
            trial = initial(fn, attach(spec, row["content"]))
    except (ValueError, TypeError, RecursionError, KeyError):
        return {"status": "INVALID"}, None
    r = trial.report
    checks = {k: c.status for k, c in r.checks.items()}
    status = "PASS" if r.verdict == "PROVED" else "FAIL"
    if r.domain.status != "sat" or any(s not in ("sat", "unsat") for s in checks.values()):
        status = "INCONCLUSIVE"
    return dict(status=status, checks=checks), trial


def study(sample):
    rng = random.Random(3801)
    prepared = prepare()
    names = list(prepared)
    rng.shuffle(names)
    for name in names:
        family, fn, source, specs = prepared[name]
        seed_row = sample(name, "seed", message("seed", source, specs, None, None), None)
        outcome, seed = assess(fn, specs[0], seed_row, "seed")
        result = dict(case=name, family=family, seed=outcome, repairs={})
        if seed and eligible(seed.report):
            arms = list(ARMS)
            rng.shuffle(arms)
            for arm in arms:
                values = seed.report.checks["exit"].assignment if arm == "witness" else None
                make = lambda w: message(arm, source, specs, seed, w)
                row = sample(name, arm, make, values)
                target = seed.text if arm in ("witness", "add") else specs[0]
                result["repairs"][arm] = assess(fn, target, row, arm)[0]
            result["repairs"]["template"] = template_repair(fn, seed.text)
        yield result


def capture(path):
    key = os.environ["DEEPSEEK_API_KEY"]
    with path.open("x", encoding="utf8") as out:
        def sample(name, arm, make, values):
            msg = make(values) if callable(make) else make
            row = dict(case=name, arm=arm, witness=values, digest=digest(msg), temperature=TEMP)
            start = perf_counter()
            try:
                row.update(request(msg, key, temperature=TEMP))
            except (OSError, LookupError, ValueError, TypeError) as exc:
                row.update(error=type(exc).__name__, http_status=getattr(exc, "code", None))
            row["generation_ms"] = round(1000 * (perf_counter() - start), 2)
            print(json.dumps(row), file=out, flush=True)
            if row.get("http_status") in (400, 401, 402, 403, 404, 429):
                raise ValueError("provider stopped the run")
            return row
        return list(study(sample))


def replay(path):
    records = {}
    for line in path.read_text(encoding="utf8").splitlines():
        row = json.loads(line)
        key = row["case"], row["arm"]
        if key in records:
            raise ValueError("duplicate sample")
        records[key] = row

    def sample(name, arm, make, values):
        row = records.pop((name, arm), None)
        if not row or row.get("temperature") != TEMP:
            raise ValueError("missing sample or changed temperature")
        if (arm == "witness") != isinstance(row.get("witness"), dict):
            raise ValueError("unexpected witness")
        msg = make(row["witness"]) if callable(make) else make
        if digest(msg) != row["digest"]:
            raise ValueError("changed prompt")
        return row

    results = list(study(sample))
    if records:
        raise ValueError("unused samples")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--capture", type=Path, help="12 to 60 paid calls")
    group.add_argument("--replay", type=Path)
    args = parser.parse_args()
    for result in capture(args.capture) if args.capture else replay(args.replay):
        print(json.dumps(result))
