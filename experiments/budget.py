"""Fixed-budget pilot: independent AA, BB, AB draws. No adaptive selection."""
import argparse
import json
import os
import random
from pathlib import Path
from time import perf_counter

from .paired import attach, contracts, digest, prompt, request
from proof_forge.crosscheck import gate
from proof_forge.frontend import parse
from proof_forge.symbolic import build, read_spec
from proof_forge.core import verify

SEED = 3701
TEMP = 0.6
ARMS = ("AA", "BB", "AB")
# Family, program, precondition, two equivalent postconditions.
TASKS = {
    "refund": ("linear", """def refund(n, cash):
    while n > 0:
        n -= 1
        cash += 6
    return cash
""", "old_n >= 0", "result == old_cash + 6 * old_n",
               "result - old_cash == 3 * (old_n + old_n)"),
    "stock": ("linear", """def stock(n):
    x = 5
    y = 2
    while n > 0:
        x += 4
        y += 1
        n -= 1
    return x - y
""", "old_n >= 0", "result == 3 * old_n + 3",
              "result == (5 + 4 * old_n) - (2 + old_n)"),
    "tickets": ("division", """def tickets(n):
    paid = 0
    while n > 0:
        paid += 1
        n -= 3
    return paid
""", "old_n >= 0", "result == (old_n + 2) // 3",
                "3 * result >= old_n and 3 * result < old_n + 3"),
    "week": ("division", """def week(day):
    while day > 7:
        day -= 7
    return day
""", "old_day >= 1", "result == (old_day - 1) % 7 + 1",
             "result >= 1 and result <= 7 and (old_day - result) % 7 == 0"),
    "spend": ("bounds", """def spend(n, cash):
    while n > 0 and cash >= 2:
        n -= 1
        cash -= 2
    return cash
""", "old_cash >= 0 and old_n >= 0",
              "(old_cash >= 2 * old_n and result == old_cash - 2 * old_n) or (old_cash < 2 * old_n and result == old_cash % 2)",
              "result >= 0 and result >= old_cash - 2 * old_n and (result == old_cash - 2 * old_n or result == old_cash % 2) and (result < 2 or result == old_cash - 2 * old_n)"),
    "cap": ("bounds", """def cap(x, limit):
    while x < limit:
        x += 1
    return x
""", "old_limit >= 0",
            "(old_x < old_limit and result == old_limit) or (old_x >= old_limit and result == old_x)",
            "result >= old_limit and result >= old_x and (result == old_x or result == old_limit)"),
    "cycle": ("periodic", """def cycle(n):
    pos = 0
    while n > 0:
        pos = (pos + 1) % 3
        n -= 1
    return pos
""", "old_n >= 0", "result == old_n % 3",
              "result >= 0 and result < 3 and (result - old_n) % 3 == 0"),
    "relay": ("periodic", """def relay(n):
    sign = 1
    while n > 0:
        sign = -sign
        n -= 1
    return sign
""", "old_n >= 0", "result == 1 - 2 * (old_n % 2)",
              "(old_n % 2 == 0 and result == 1) or (old_n % 2 == 1 and result == -1)"),
}


def prepare():
    prepared = {}
    for name, (_, *task) in TASKS.items():
        fn = parse(task[0])
        specs = contracts(task)
        status, _ = gate(fn, [read_spec(s, False)["contract"] for s in specs], 5000)
        if status != "EQUIVALENT":
            raise ValueError((name, status))
        prepared[name] = fn, specs
    return prepared


def schedule(prepared):
    jobs = []
    for name, (_, specs) in prepared.items():
        for arm in ARMS:
            for slot, side in enumerate(arm):
                msg = prompt(TASKS[name][1], specs["AB".index(side)])
                jobs.append((name, arm, slot, msg))
    random.Random(SEED).shuffle(jobs)
    return jobs


def capture(path):
    key = os.environ.get("DEEPSEEK_API_KEY")
    if not key:
        raise ValueError("missing key")
    jobs = schedule(prepare())
    with path.open("x", encoding="utf8") as out:
        for name, arm, slot, msg in jobs:
            row = dict(case=name, arm=arm, slot=slot, digest=digest(msg), temperature=TEMP)
            start = perf_counter()
            try:
                row.update(request(msg, key, temperature=TEMP))
            except (OSError, ValueError, LookupError, TypeError) as exc:
                row.update(error=type(exc).__name__, http_status=getattr(exc, "code", None))
            row["generation_ms"] = round(1000 * (perf_counter() - start), 2)
            print(json.dumps(row), file=out, flush=True)
            if row.get("http_status") in (400, 401, 402, 403, 404, 429):
                break


def check(fn, specs, row):
    if "error" in row:
        return dict(status="REQUEST_ERROR")
    try:
        reports = [verify(build(fn, attach(spec, row["content"])), 5000) for spec in specs]
    except (KeyError, ValueError, TypeError, RecursionError):
        return dict(status="INVALID")
    checks = [{k: v.status for k, v in r.checks.items()} for r in reports]
    if any(r.domain.status != "sat" for r in reports):
        return dict(status="INCONCLUSIVE", checks=checks)
    for key in checks[0]:
        if {c[key] for c in checks} == {"sat", "unsat"}:
            raise ValueError("inconsistent obligations")
    if any(v not in ("sat", "unsat") for c in checks for v in c.values()):
        return dict(status="INCONCLUSIVE", checks=checks)
    return dict(status="PASS" if all(r.verdict == "PROVED" for r in reports) else "FAIL",
                checks=checks)


def evaluate(path):
    prepared = prepare()
    jobs = {(n, a, i): digest(msg) for n, a, i, msg in schedule(prepared)}
    samples = {}
    for line in path.read_text(encoding="utf8").splitlines():
        row = json.loads(line)
        key = row["case"], row["arm"], row["slot"]
        if (key not in jobs or key in samples or jobs[key] != row["digest"]
                or row["temperature"] != TEMP):
            raise ValueError("unexpected, stale or duplicate sample")
        samples[key] = row
    if samples.keys() != jobs.keys():
        raise ValueError("incomplete schedule")
    for name, (fn, specs) in prepared.items():
        arms = {}
        for arm in ARMS:
            pair = [samples[name, arm, i] for i in range(2)]
            results = [check(fn, specs, r) for r in pair]
            arms[arm] = dict(win=any(r["status"] == "PASS" for r in results),
                             results=results, tokens=sum((r.get("usage") or {}).get("total_tokens", 0)
                                                        for r in pair))
        delta = int(arms["AB"]["win"]) - sum(arms[a]["win"] for a in ("AA", "BB")) / 2
        yield dict(case=name, family=TASKS[name][0], arms=arms, delta=delta)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--capture", type=Path, help="48 paid DeepSeek requests")
    group.add_argument("--replay", type=Path)
    args = parser.parse_args()
    if args.capture:
        capture(args.capture)
    else:
        for row in evaluate(args.replay):
            print(json.dumps(row))
