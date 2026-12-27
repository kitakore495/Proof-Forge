"""v4.3. Offline by default. Only collect can issue model requests."""
import argparse
import ast
import hashlib
from itertools import combinations
import json
from pathlib import Path
from time import monotonic

from experiments.hidden_cases import CASES
from proof_forge import provider, relations
from proof_forge.recheck import identity
from proof_forge.sequence import GOALS, analyze_scan, parse_scan

ROOT = Path(__file__).parent
FROZEN = ROOT / "hidden_baseline.jsonl"
ANSWERS = ROOT / "hidden_answers.jsonl"


def batches(items):
    items = list(dict.fromkeys(items))
    for i in range(0, len(items), 12):
        yield items[i:i+12]


def sources(source, names):
    """Literal arithmetic subtrees, then unary renaming and a bounded grammar."""
    tree = ast.parse(source)
    visible, renamed = [], []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.BinOp, ast.UnaryOp)):
            continue
        used = {v.id for v in ast.walk(node) if isinstance(v, ast.Name)}
        if not used or not used <= set(names):
            continue
        expr = ast.unparse(node)
        visible.append(expr)
        if len(used) == 1:
            for name in names:
                copy = ast.parse(expr, mode="eval")
                for v in ast.walk(copy):
                    if isinstance(v, ast.Name):
                        v.id = name
                renamed.append(ast.unparse(copy))
    for label, items in [("visible", visible), ("rename", renamed)]:
        for group in batches(items):
            yield label, group
    constants = sorted({n.value for n in ast.walk(tree) if isinstance(n, ast.Constant)
                        and type(n.value) is int and n.value > 0})
    for k in constants:
        for op in ["-", "+", "//", "%"]:
            yield "grammar", [f"{name} {op} {k}" for name in names]
        for group in batches(f"({x} - {y}) % {k}" for x, y in combinations(names, 2)):
            yield "grammar", group


def prompts(g, source, names):
    aliases = relations.labels(g, names)
    direct = relations.relation_prompt(source, GOALS[g], names, aliases)
    feature = relations.feature_prompt(source, GOALS[g], names, aliases)
    return {"direct": direct, "features": feature}


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def verify(source, spec, obj=None):
    start = monotonic()
    try:
        out = analyze_scan(source, spec, 0, candidates=json.dumps(obj) if obj else None)
    except (ValueError, SyntaxError, RecursionError):
        if obj is None:
            raise
        return dict(status="INVALID")
    row = dict(status=out["status"], ms=round(1000*(monotonic()-start)),
               search=out.get("feature_search"), method=out.get("method"))
    if out["status"] == "PROVED":
        replay = analyze_scan(source, out["proof"], 0)
        if replay.get("method") not in ("supplied", "direct"):
            raise ValueError("recheck failed")
        row["rules"] = out["relations"]
    return row


def prepare(case):
    name, g, src, (a, b) = case
    spec = f'[sequence]\ngoal="{g}"'
    names = list(parse_scan(src, g)[2])
    bad = analyze_scan(src.replace(a, b), spec, 5)
    if bad["status"] != "DISPROVED":
        raise ValueError("control failed: " + name)
    row = dict(name=name, identity=identity(src, spec), local=verify(src, spec),
               error=bad["evidence"], baseline=[])
    if row["local"]["status"] == "UNKNOWN":
        row["hashes"] = {k: digest(v) for k, v in prompts(g, src, names).items()}
        for label, group in sources(src, names):
            test = verify(src, spec, {"features": group})
            row["baseline"].append(dict(label=label, inputs=group, **test))
            if test["status"] == "PROVED":
                break
    return row


def read(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines()]


def jobs():
    for i, (case, row) in enumerate(zip(CASES, read(FROZEN), strict=True)):
        name, g, src, _ = case
        spec = f'[sequence]\ngoal="{g}"'
        if row["name"] != name or row["identity"] != identity(src, spec):
            raise ValueError("case drift")
        if row["local"]["status"] != "UNKNOWN":
            continue
        names = list(parse_scan(src, g)[2])
        messages = prompts(g, src, names)
        for arm in list(messages)[::1 if i % 2 else -1]:
            text = messages[arm]
            if row["hashes"][arm] != digest(text):
                raise ValueError("prompt drift")
            yield name, arm, text, src, spec, names, row


def collect():
    key = provider.configured_key()
    if not key:
        raise ValueError("missing key")
    for name, arm, text, *_ in jobs():
        row = dict(name=name, arm=arm, prompt_hash=digest(text))
        try:
            answer = provider.request(text, key, timeout=30)
            row.update(model=answer["model"], usage=answer["usage"])
            obj = json.loads(answer["content"])
            if not isinstance(obj, dict) or set(obj) != {"relations" if arm == "direct" else arm}:
                raise ValueError
            row["answer"] = obj
        except (ValueError, OSError, LookupError, TypeError) as exc:
            row["error"] = type(exc).__name__
        print(json.dumps(row), flush=True)


def replay():
    for job, answer in zip(jobs(), read(ANSWERS), strict=True):
        name, arm, text, src, spec, names, row = job
        if (name, arm, digest(text)) != (answer["name"], answer["arm"], answer["prompt_hash"]):
            raise ValueError("archive drift")
        obj = answer.get("answer")
        result = verify(src, spec, obj) if obj else dict(status="NO_RESPONSE")
        out = dict(name=name, arm=arm, result=result)
        if arm == "features" and result["status"] == "PROVED":
            seen = {x for label, group in sources(src, names) if label == "visible" for x in group}
            features = result["search"]["atoms"]
            kept = [x for x in features if x in seen]
            out["absent"] = [x for x in features if x not in seen]
            out["without_absent"] = verify(src, spec, {"features": kept} if kept else None)
        print(json.dumps(out), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("prepare", "collect", "replay"), nargs="?", default="replay")
    mode = parser.parse_args().mode
    if mode == "prepare":
        for case in CASES:
            print(json.dumps(prepare(case)), flush=True)
    elif mode == "collect":
        collect()
    else:
        replay()
