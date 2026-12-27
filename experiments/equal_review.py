"""Equal candidate ceilings, one batch per source. Offline unless collecting."""
import argparse
import ast
import json
from pathlib import Path

from experiments.hidden_audit import zero_inputs
from experiments.hidden_review import ANSWERS, digest, jobs, read, sources, verify
from experiments.relations_set import scan
from experiments.stream_review import GOALS, spec
from proof_forge import provider, relations
from proof_forge.sequence import analyze_scan, parse_scan

PATH = Path(__file__).with_name("equal_answers.jsonl")
LIMIT = 6


def natural():
    # Alternative implementations, same targets as the fixed suite.
    for key, goal, start, update, result in [
        ("121", "profit", "prev=xs[0]; gain,best=0,0",
         "gain=max(0,gain+x-prev); best=max(best,gain); prev=x", "best"),
        ("53", "nonempty", "best=xs[0]; total,low=0,0",
         "total+=x; best=max(best,total-low); low=min(low,total)", "best"),
        ("198", "gap1", "odd,even=0,0",
         "odd,even=even,max(even,odd+x)", "even"),
        ("1749", None, "s,low,high=0,0,0",
         "s+=x; low=min(low,s); high=max(high,s)", "high-low"),
        ("1732", None, "altitude,highest=0,0",
         "highest=max(highest,altitude+x); altitude+=x", "highest"),
        ("485", None, "i,best,last=0,0,0",
         "i+=1\n        if x!=1:\n            last=i\n        best=max(best,i-last)", "best"),
        ("2016", None, "prev=xs[0]; gain=0; best=-1",
         "gain=max(0,gain+x-prev)\n        if gain>0:\n            best=max(best,gain)\n        prev=x", "best"),
    ]:
        target = spec(GOALS[key]) if goal is None else f'[sequence]\ngoal="{goal}"'
        yield key, goal or "compose", scan(start, update, result), target


def symbolic(source, names):
    item = next(n.target.id for n in ast.walk(ast.parse(source)) if isinstance(n, ast.For))
    ordered = list(zero_inputs(source, names, item))
    for _, group in sources(source, names):
        ordered.extend(group)
    return list(dict.fromkeys(ordered))[:LIMIT]


def compare(key, source, target, names, answer):
    out = dict(key=key)
    for arm, features in [("symbolic", symbolic(source, names)),
                          ("model", answer.get("features", []))]:
        if not isinstance(features, list) or not features:
            out[arm] = dict(status="NO_PROPOSAL")
            continue
        inputs = features[:LIMIT]
        out[arm] = dict(inputs=inputs, **verify(source, target, {"features": inputs}))
    return out


def history():
    for job, record in zip(jobs(), read(ANSWERS), strict=True):
        key, arm, text, source, target, names, _ = job
        if (key, arm, digest(text)) != (record["name"], record["arm"], record["prompt_hash"]):
            raise ValueError("archive mismatch")
        if arm == "features":
            yield compare(key, source, target, names, record["answer"])


def fresh(mode):
    records = iter(read(PATH)) if mode == "replay" else None
    for key, kind, source, target in natural():
        data = analyze_scan(source, target, 5)
        if data["status"] == "PROVED":
            if mode != "collect":
                yield dict(key=key, local=data["status"], method=data["method"])
            continue
        if data["status"] != "UNKNOWN":
            raise ValueError((key, data["status"]))
        names = list(parse_scan(source, kind)[2])
        text = relations.feature_prompt(source, data["contract"]["ensures"], names, data["roles"])
        header = dict(key=key, local=data["status"], prompt_hash=digest(text))
        if mode == "prepare":
            yield dict(header, symbolic=symbolic(source, names))
        elif mode == "collect":
            try:
                reply = provider.request(text, provider.configured_key(), timeout=30)
                header.update(model=reply["model"], usage=reply["usage"])
                header["answer"] = json.loads(reply["content"])
            except (OSError, ValueError, TypeError, LookupError) as exc:
                header["error"] = type(exc).__name__
            yield header
        else:
            saved = next(records)
            if any(saved[k] != v for k, v in header.items()):
                raise ValueError("prompt drift")
            yield dict(compare(key, source, target, names, saved.get("answer", {})), **header)
    if records is not None and list(records):
        raise ValueError("unexpected records")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["prepare", "collect", "replay", "history"])
    mode = parser.parse_args().mode
    for row in history() if mode == "history" else fresh(mode):
        print(json.dumps(row), flush=True)
