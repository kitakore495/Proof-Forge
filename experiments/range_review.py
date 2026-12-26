"""Compare local baselines and replay the SAME one-shot proposal on both."""
import argparse
import json
from pathlib import Path
from time import monotonic

from proof_forge.sequence import analyze_scan
from .range_cases import CASES


def run(source, spec, **kwargs):
    start = monotonic()
    info = analyze_scan(source, spec, 8, **kwargs)
    row = {key: info[key] for key in ("status", "method", "ranges", "api_calls", "usage",
                                     "model", "proposal_error", "evidence") if key in info}
    row["ms"] = round(1000 * (monotonic() - start))
    row["last"] = info["steps"][-1] if info["steps"] else None
    return row


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--live", action="store_true", help="send baseline UNKNOWN cases to DeepSeek")
    group.add_argument("--replay", type=Path, help="saved JSONL from --live")
    parser.add_argument("--finite", action="store_true", help="post-hoc small-set control")
    args = parser.parse_args()
    cache = {}
    if args.replay:
        for line in args.replay.read_text(encoding="utf-8-sig").splitlines():
            cache_row = json.loads(line)
            cache[cache_row["case"]] = cache_row.get("candidate")
    for case, kind, correct, source in CASES:
        spec = f'[sequence]\ngoal="{kind}"'
        old = run(source, spec, mode="full")
        new = run(source, spec)
        row = dict(case=case, correct=correct, old=old, new=new)
        if args.finite:
            row["finite"] = run(source, spec, mode="finite")
        candidate = cache.get(case)
        if args.live and old["status"] == "UNKNOWN":
            live = run(source, spec, mode="full", deepseek=True)
            row["live"] = live
            if live["last"] and live["last"]["method"] == "deepseek":
                candidate = live["last"].get("relations")
        if candidate:
            row["candidate"] = candidate
        if args.live or args.replay:
            for label, mode in (("old", "full"), ("new", "ranges")):
                original = row[label]
                if original["status"] == "UNKNOWN" and candidate:
                    original = run(source, spec, mode=mode,
                                   candidates=json.dumps({"relations": candidate}))
                row[label + "_plus"] = original["status"]
        print(json.dumps(row, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
