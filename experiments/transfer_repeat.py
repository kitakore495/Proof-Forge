"""Post-hoc v3.22 prompt replication on the v3.23 frozen seed set."""
import argparse
import json
from pathlib import Path

from experiments.patch_review import ask, evaluate, fingerprint, prompt, trial
from experiments.transfer_cases import cases


def repeat(t, row, i, key):
    if t.key != row["key"] or fingerprint(t) != row["fingerprint"]:
        raise ValueError("case drift")
    saved = {k: row[k] for k in ("key", "fingerprint", "baseline", "eligible", "seed")}
    saved["group"] = t.group
    if row["eligible"]:
        order = ("replace", "append") if i % 2 == 0 else ("append", "replace")
        saved["responses"] = {m: ask(prompt(t, row["seed"], m), key) for m in order}
        saved["arms"] = evaluate(t, row["seed"], saved["responses"])
    return saved


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--deepseek", action="store_true")
    mode.add_argument("--replay", type=Path)
    args = parser.parse_args()
    if args.deepseek:
        from proof_forge.provider import configured_key
        key = configured_key()
        if not key:
            parser.error("missing provider key")
    path = args.replay or Path(__file__).with_name("transfer_samples.jsonl")
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines()]
    for i, (t, row) in enumerate(zip(cases(), rows, strict=True)):
        result = repeat(t, row, i, key) if args.deepseek else trial(t, i, archive=row)
        print(json.dumps(result, ensure_ascii=False), flush=True)
