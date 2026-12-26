"""Compare fixed proof strategies. No model request without explicit --live."""
import argparse
import json
from time import monotonic

from .relations_set import CASES
from proof_forge.sequence import analyze_scan


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="one DeepSeek request per baseline UNKNOWN")
    parser.add_argument("--extra", action="store_true", help="exploratory set, AI after full search")
    args = parser.parse_args()
    from .relations_extra import CASES as extra
    base = "full" if args.extra else "direct"
    for case, kind, correct, source in (extra if args.extra else CASES):
        for arm in ["direct", "affine", "full"] + ([base + "_ai"] if args.live else []):
            start = monotonic()
            info = analyze_scan(source, f'[sequence]\ngoal="{kind}"', 8,
                                mode=arm.split("_")[0], deepseek=arm.endswith("_ai"))
            row = dict(case=case, arm=arm, correct=correct, ms=round((monotonic()-start)*1000))
            for field in ("status", "method", "api_calls", "model", "usage", "proposal_error", "evidence"):
                if field in info:
                    row[field] = info[field]
            row["last"] = info["steps"][-1] if info["steps"] else None
            print(json.dumps(row, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
