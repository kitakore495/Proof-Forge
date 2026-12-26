"""Paired, one-proposal evaluation. Capture is explicit and separate from replay."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from time import perf_counter
from urllib.request import Request, urlopen

from proof_forge.crosscheck import compare
from proof_forge.frontend import parse
from proof_forge.synthesis import contract_only

TASKS = {
    "debit": ("""def debit(n, credit):
    while n > 0:
        credit -= 3
        n -= 1
    return credit
""", "old_n >= 0", "result == old_credit - 3 * old_n",
              "old_credit - result == old_n + old_n + old_n"),
    "remainder": ("""def remainder(n):
    while n >= 5:
        n -= 5
    return n
""", "old_n >= 0", "result == old_n % 5",
                  "result >= 0 and result < 5 and (old_n - result) % 5 == 0"),
    "clamp": ("""def clamp(x, cap):
    while x > cap:
        x -= 1
    return x
""", "old_cap >= 0", "(old_x <= old_cap and result == old_x) or (old_x > old_cap and result == old_cap)",
              "result <= old_x and result <= old_cap and (result == old_x or result == old_cap)"),
    "mirror": ("""def mirror(n):
    x = 0
    while x < n:
        x += 1
        n -= 1
    return x
""", "old_n >= 0", "result == (old_n + 1) // 2",
               "2 * result >= old_n and 2 * result <= old_n + 1"),
}


# Designed after seeing symbolic results. Positive controls only. Never sent to a model.
CONTROLS = {
    "debit": ("n >= 0 and credit - 3 * n == old_credit - 3 * old_n", "n"),
    "remainder": ("n >= 0 and n % 5 == old_n % 5", "n"),
    "clamp": ("cap == old_cap and ((old_x <= cap and x == old_x) or "
              "(old_x > cap and x >= cap))", "x - cap"),
    "mirror": ("x + n == old_n and x <= n + 1", "n - x"),
}


def contracts(task):
    _, pre, *goals = task
    return [f'[contract]\nrequires = "{pre}"\nensures = "{g}"\n' for g in goals]


def prompt(source, spec):
    return ("Give one inductive loop invariant and nonnegative strictly decreasing "
            "integer rank at guarded loop heads. Return only JSON like "
            '{"invariant":"x >= 0","rank":"x"}. Use Python expressions over loop-head '
            "variables and old_ arguments. Allow and/or/not, single comparisons, "
            "+, -, constant multiplication, // and % by positive literals. No calls.\n"
            + source + "\n" + contract_only(spec))


def digest(message):
    return hashlib.sha256(message.encode()).hexdigest()


def request(message, key, *, temperature=0):
    body = dict(model="deepseek-flash", messages=[dict(role="user", content=message)],
                response_format={"type": "json_object"}, max_tokens=1024,
                thinking={"type": "disabled"}, temperature=temperature)
    req = Request("https://api.deepseek.com/chat/completions", json.dumps(body).encode(),
                  {"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    with urlopen(req, timeout=60) as response:
        data = json.load(response)
    return dict(model=data["model"], usage=data.get("usage"),
                content=data["choices"][0]["message"]["content"])


def capture(path, tasks=None):
    key = os.getenv("DEEPSEEK_API_KEY")
    if not key:
        raise ValueError("缺少 DEEPSEEK_API_KEY，未发送请求")
    with path.open("x", encoding="utf8") as out:
        for name, task in (TASKS if tasks is None else tasks).items():
            for side, spec in zip("AB", contracts(task)):
                message = prompt(task[0], spec)
                row = dict(case=name, side=side, digest=digest(message))
                start = perf_counter()
                try:
                    row.update(request(message, key))
                except (OSError, ValueError, LookupError, TypeError) as exc:
                    row["error"] = type(exc).__name__
                    row["http_status"] = getattr(exc, "code", None)
                    if row["http_status"] in (400, 401, 402, 403, 404, 429):
                        print(json.dumps(row), file=out, flush=True)
                        return
                row["generation_ms"] = round((perf_counter() - start) * 1000, 2)
                print(json.dumps(row), file=out, flush=True)


def attach(spec, content):
    hint = json.loads(content)
    if (not isinstance(hint, dict) or set(hint) != {"invariant", "rank"}
            or any(not isinstance(x, str) or not x.strip() or len(x) > 2048 for x in hint.values())):
        raise ValueError("invalid hint")
    return spec + "[proof]\n" + "".join(f"{k} = {json.dumps(v)}\n" for k, v in hint.items())


def replay(name, task, records):
    specs = contracts(task)
    errors, meta = {}, {}
    for i, side in enumerate("AB"):
        row = records.get((name, side))
        if not row or row.get("digest") != digest(prompt(task[0], specs[i])):
            errors[side] = "missing_or_changed"
            continue
        meta[side] = {k: row.get(k) for k in ("model", "usage", "generation_ms", "error")}
        if "error" in row:
            errors[side] = "request_failed"
            continue
        try:
            specs[i] = attach(specs[i], row["content"])
        except (KeyError, TypeError, ValueError, RecursionError):
            errors[side] = "invalid_response"
    if errors:
        return dict(status="INCOMPLETE_PAIR", errors=errors, metadata=meta)
    try:
        result = compare(parse(task[0]), *specs, mode="supplied")
    except (ValueError, RecursionError):
        return dict(status="INVALID_PROPOSAL", metadata=meta)
    return dict(result, metadata=meta)


def rows(path=None):
    records = {}
    if path:
        for line in path.read_text(encoding="utf8").splitlines():
            row = json.loads(line)
            key = row["case"], row["side"]
            if key in records:
                raise ValueError("重复候选，拒绝择优")
            records[key] = row
    for name, task in TASKS.items():
        for arm in ("base", "recover", "balance"):
            yield dict(case=name, arm=arm, **compare(parse(task[0]), *contracts(task), mode=arm))
        invariant, rank = CONTROLS[name]
        raw = json.dumps(dict(invariant=invariant, rank=rank))
        specs = [attach(s, raw) for s in contracts(task)]
        yield dict(case=name, arm="control", **compare(parse(task[0]), *specs, mode="supplied"))
        if path:
            yield dict(case=name, arm="replay", **replay(name, task, records))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--capture", type=Path, help="send 8 requests to DeepSeek and save responses")
    group.add_argument("--replay", type=Path)
    args = parser.parse_args()
    try:
        if args.capture:
            capture(args.capture)
        else:
            for item in rows(args.replay):
                print(json.dumps(item))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
