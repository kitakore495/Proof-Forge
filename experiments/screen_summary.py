"""Summarize one screen_review JSONL run. No extra solver calls."""
from collections import Counter
import json
from pathlib import Path
import sys

from experiments.adaptive_review import read
from experiments.screen_cases import BUDGET


def summary(rows):
    results = {}
    for row in rows:
        if "screen" not in row:
            continue
        g = results.setdefault(row["group"], Counter())
        g["cases"] += 1
        for cost in ("shared", "enumerate", "bank", "audit"):
            g[cost + "_ms"] += row[cost + "_ns"] / 1e6
        for arm in ("direct", "screen"):
            r = row[arm]
            if len(r["sent"]) > BUDGET:
                raise ValueError("over budget")
            g[arm + "_sent"] += len(r["sent"])
            g[arm + "_proved"] += int(r["proved"])
            for key, value in r["ns"].items():
                g[arm + "_" + key + "_ms"] += value / 1e6
        if row["audited"] != len(row["screen"]["skipped"]):
            raise ValueError("incomplete audit")
        g["audited"] += row["audited"]
    results["total"] = Counter()
    for k, v in results.items():
        if k != "total":
            results["total"].update(v)
    for v in results.values():
        v["screen_with_bank_ms"] = v["screen_total_ms"] + v["bank_ms"]
    return {g: {k: round(n, 3) for k, n in v.items()} for g, v in results.items()}


if __name__ == "__main__":
    print(json.dumps(summary(read(Path(sys.argv[1]))), indent=2))
