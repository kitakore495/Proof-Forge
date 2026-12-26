"""Pinned public safety evaluation. No programs or model outputs are executed."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
from time import perf_counter

from proof_forge.invtrack import proposal, read_system, search, verify
from proof_forge.core import query
from .paired import digest, request

ROOT = Path(__file__).with_name("sygus2016")
TEMP = 0.6
ARMS = ("symbolic", "model", "combined")


def reason(name):
    if re.search(r"_vars|_simp|-new", name):
        return "variant"
    if name in {"inc", "dec", "w1"}:
        return "development_overlap"
    return "included"


def inventory():
    files = sorted(ROOT.glob("*.sl"))
    if len(files) != 67:
        raise ValueError("incomplete 2016 snapshot")
    for p in files:
        text = p.read_text(encoding="utf8")
        sys = read_system(text)
        if query(sys.pre, 5000).status != "sat":
            raise ValueError("unconfirmed domain: " + p.name)
        yield dict(case=p.stem, sha256=digest(text), variables=len(sys.current),
                   selection=reason(p.stem))


def prompt(text):
    return ("Find one inductive safety invariant for this integer transition system. "
            "pre implies I, I and trans imply I on next state, I implies post. "
            "A variable ending in ! is next state. Unconstrained variables are arbitrary. "
            "Return only JSON like {\"invariant\":\"x >= 0 and x <= y\"}. Use current "
            "variables, Python single comparisons, and/or/not, +, -, constant multiplication. "
            "No calls, no chained comparisons, no explanations.\n" + text)


def jobs():
    manifest = list(inventory())
    if manifest != json.loads((ROOT / "manifest.json").read_text(encoding="utf8")):
        raise ValueError("snapshot changed")
    for item in manifest:
        if item["selection"] == "included":
            name = item["case"]
            text = (ROOT / (name + ".sl")).read_text(encoding="utf8")
            yield name, read_system(text), prompt(text)


def capture(path):
    key = os.environ["DEEPSEEK_API_KEY"]
    with path.open("x", encoding="utf8") as out:
        for name, _, message in jobs():
            row = dict(case=name, digest=digest(message), temperature=TEMP)
            start = perf_counter()
            try:
                row.update(request(message, key, temperature=TEMP))
            except (OSError, ValueError, LookupError, TypeError) as exc:
                row.update(error=type(exc).__name__, http_status=getattr(exc, "code", None))
            row["generation_ms"] = round(1000 * (perf_counter() - start), 2)
            print(json.dumps(row), file=out, flush=True)
            if row.get("http_status") in (400, 401, 402, 403, 404, 429):
                raise ValueError("provider stopped run")


def evaluate(path):
    samples = {}
    for line in path.read_text(encoding="utf8").splitlines():
        row = json.loads(line)
        if row["case"] in samples:
            raise ValueError("duplicate sample")
        samples[row["case"]] = row
    rows = []
    for name, sys, message in jobs():
        row = samples.pop(name, None)
        if not row or row["digest"] != digest(message) or row["temperature"] != TEMP:
            raise ValueError("missing or mismatched proposal: " + name)
        symbolic = search(sys)
        inv = None
        if "error" in row:
            model = dict(status="REQUEST_ERROR")
        else:
            try:
                inv = proposal(sys, row["content"])
            except (KeyError, TypeError, ValueError, RecursionError):
                model = dict(status="INVALID")
            else:
                model = verify(sys, inv)
        combined = search(sys, inv) if inv is not None else symbolic.copy()
        rows.append(dict(case=name, symbolic=symbolic, model=model, combined=combined,
                         fallback=inv is None, generation_ms=row["generation_ms"],
                         tokens=(row.get("usage") or {}).get("total_tokens")))
    if samples:
        raise ValueError("unrecognized samples")
    return rows


def report(rows):
    solved = {arm: {r["case"] for r in rows if r[arm]["status"] == "SAFE"} for arm in ARMS}
    s, m, c = (solved[a] for a in ARMS)
    return dict(total=len(rows), tokens=sum(r["tokens"] or 0 for r in rows),
                counts={a: dict(Counter(r[a]["status"] for r in rows)) for a in ARMS},
                symbolic_only=sorted(s-m), model_only=sorted(m-s),
                shared=sorted(s & m), joint_gain=sorted(c-(s | m)),
                joint_loss=sorted((s | m)-c), none=sorted({r["case"] for r in rows}-s-m-c))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--capture", type=Path, help="23 paid calls")
    group.add_argument("--replay", type=Path)
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    if args.capture:
        capture(args.capture)
    else:
        rows = evaluate(args.replay)
        print(json.dumps(rows if args.details else report(rows), indent=2))
