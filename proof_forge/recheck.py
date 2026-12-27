"""Verify an archived result against externally supplied source and contract.

Hashes detect mixups, not malicious edits. Never trust the archived verdict,
VC statuses, metadata or model output as evidence.
"""
import hashlib
import json
import tomllib

from .composition import replay_bound, replay_minimum
from .core import verify
from .frontend import parse
from .symbolic import build
from .synthesis import contract_only


def identity(source, spec):
    return hashlib.sha256(json.dumps([source, spec]).encode()).hexdigest()


def load_report(source, spec, raw):
    r = json.loads(raw)
    if (not isinstance(r, dict) or r.get("identity") != identity(source, spec)
            or r.get("timeout") or not (
                (r.get("status") == "PROVED" and isinstance(r.get("proof"), str)) or
                (r.get("status") == "UNKNOWN" and "contract" in tomllib.loads(spec)
                 and (r.get("composition") or {}).get("outcome") == "exhausted"))):
        raise ValueError("报告不匹配。请使用原始程序、原始规约和可复查的 v4 报告")
    return r


def integer_report(source, spec, archive, ms):
    fn = parse(source)
    contract = contract_only(spec)
    if archive["status"] == "UNKNOWN":
        trace = archive["composition"]
        size = len(trace["pool"])
        replay_bound(fn, contract, trace, size, ms)
        return dict(function=fn.name, status="UNKNOWN", api_calls=0,
                    rechecked="exhausted", pool_size=size,
                    conflict_size=len(trace.get("conflict", {}).get("indices", [])))
    text = archive["proof"]
    if contract_only(text) != contract:
        raise ValueError("报告中的证明改变了原始规约")
    report = verify(build(fn, text), ms)
    result = dict(function=fn.name, status=report.verdict, api_calls=0,
                  rechecked="integer", domain=report.domain.status,
                  checks={k: c.status for k, c in report.checks.items()})
    if report.verdict != "PROVED":
        return result
    trace = archive.get("composition") or {}
    if trace.get("outcome") == "minimum" or (archive.get("selected") or {}).get("method") == "compose":
        replay = replay_minimum(fn, contract, trace, ms)
        if replay.text != text or replay.report.verdict != "PROVED":
            raise ValueError("组合证据与最终证明不一致")
        result["minimum"] = len(trace["chosen"])
    return result


def sequence_spec(spec, archive):
    """Check the actual archived target before running any list checker."""
    original, stored = tomllib.loads(spec), tomllib.loads(archive["proof"])
    # Match types too: Python treats True, 1 and 1.0 as equal.
    def canonical(obj):
        return json.dumps(obj, sort_keys=True, allow_nan=False)

    seq = "sequence" in original
    if seq:
        if set(original) != {"sequence"} or set(original["sequence"]) - {"relations"} not in (
                {"goal"}, {"compose"}):
            raise ValueError("列表规约字段无效")
        original["sequence"].pop("relations", None)
        rules = stored["sequence"].pop("relations", None)
    if canonical(original) != canonical(stored):
        raise ValueError("报告中的列表目标已改变")
    if not seq:
        return spec
    # Older direct mappings stored the actual equalities only in the report.
    if rules is None:
        if archive.get("method") != "direct":
            raise ValueError("报告缺少前缀关系")
        rules = archive["relations"]
    elif "relations" in archive and archive["relations"] != rules:
        raise ValueError("报告中的两份前缀关系不一致")
    return "[sequence]\n" + "".join(
        f"{k} = {json.dumps(v, ensure_ascii=False)}\n"
        for k, v in dict(stored["sequence"], relations=rules).items())
