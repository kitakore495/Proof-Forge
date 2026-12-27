"""Frozen cross-algorithm audit. No model requests by default."""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
from time import monotonic

from experiments.leetcode_suite import URLS, controls, tasks
from proof_forge import frontend, provider
from proof_forge.check_cli import bounded
from proof_forge.sequence import parse_scan

BOUND = 8
BUDGET = 15000


def digest(t):
    # Additional control cases can be synthetic and have no platform URL.
    obj = dict(**asdict(t), bound=BOUND, budget=BUDGET, url=URLS.get(t.number))
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()


def run(t, candidate=None, *, classic=True):
    if t.spec is None:
        # Syntax probe only. Never check a weaker or unrelated contract.
        try:
            if t.parser == "integer":
                frontend.parse(t.source)
            else:
                parse_scan(t.source, "maximum" if t.parser == "nonempty" else "sum")
        except (SyntaxError, ValueError) as exc:
            return dict(status="FRONTEND_AND_SPEC", reason=str(exc), gap=t.gap)
        return dict(status="SPEC_GAP", gap=t.gap)
    return bounded(dict(source=t.source, spec=t.spec, deepseek=False,
                        candidates=None if candidate is None else json.dumps([candidate]),
                        budget_ms=BUDGET, bound=BOUND, classic=classic))


def profile(result):
    if result.get("timeout"):
        return "TIMEOUT"
    if result["status"] == "INPUT_ERROR":
        return "INPUT_ERROR"
    return result["status"]


def audit(t):
    result = run(t)
    return dict(key=t.key, digest=digest(t), family=t.family, group=t.group,
                status=profile(result), result=result)


def eligible(t, row):
    return (row["status"] == "UNKNOWN" and t.variant != "bug" and t.spec is not None
            and t.spec.startswith("[contract]") and "while " in t.source
            and bool(row["result"].get("selected")))


def message(t, row, mode):
    text = provider.prompt(t.source, t.spec)
    if mode == "feedback":
        last = row["result"]["selected"]
        text += ("\nPrevious local attempt and failed proof obligations. These states "
                 "need not be reachable. Repair the invariant and rank.\n" +
                 json.dumps({k: last[k] for k in ("invariant", "rank", "failures")}))
    return text


def propose(t, row, mode, key):
    prompt = message(t, row, mode)
    data = dict(key=t.key, digest=digest(t), mode=mode,
                prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest())
    start = monotonic()
    try:
        response = provider.request(prompt, key, timeout=40)
        data.update(model=response["model"], usage=response.get("usage"))
        obj = json.loads(response["content"])
        if not isinstance(obj, dict) or set(obj) != {"invariant", "rank"} or not all(
                isinstance(v, str) and 0 < len(v) <= 2048 for v in obj.values()):
            raise ValueError
    except (OSError, LookupError, ValueError, TypeError, RecursionError) as exc:
        data.update(status="NO_PROPOSAL", error=type(exc).__name__)
    else:
        data["candidate"] = obj
    data["model_ms"] = round((monotonic()-start)*1000)
    return data


def assist(t, data):
    if data["digest"] != digest(t) or data["key"] != t.key:
        raise ValueError("case changed")
    if "candidate" not in data:
        return data
    result = run(t, data["candidate"])
    selected = result.get("selected") or {}
    credited = (result["status"] == "PROVED" and selected.get("method", "").startswith("candidate#"))
    return dict(**data, verified=profile(result), credited=credited, result=result)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--deepseek", action="store_true")
    mode.add_argument("--replay", type=Path)
    args = parser.parse_args()
    suite = [*tasks(), *controls()]
    if args.replay:
        index = {t.key: t for t in suite}
        for line in args.replay.read_text(encoding="utf-8-sig").splitlines():
            data = json.loads(line)
            for k in ("result", "verified", "credited"):
                data.pop(k, None)
            print(json.dumps(assist(index[data["key"]], data)), flush=True)
    elif args.deepseek:
        if not args.baseline:
            parser.error("--deepseek requires --baseline")
        rows = [json.loads(s) for s in args.baseline.read_text(encoding="utf-8-sig").splitlines()]
        pairs = list(zip(suite, rows, strict=True))
        if any(r["key"] != t.key or r["digest"] != digest(t) for t, r in pairs):
            parser.error("baseline cases changed")
        key = provider.configured_key()
        if not key:
            parser.error("missing local provider key")
        for t, row in pairs:
            if eligible(t, row):
                for arm in ("direct", "feedback"):
                    print(json.dumps(assist(t, propose(t, row, arm, key))), flush=True)
    else:
        for t in suite:
            print(json.dumps(audit(t), ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
