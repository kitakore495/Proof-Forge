"""Paired proof transport: separate proposal differences from verification differences."""
import argparse
import json
from dataclasses import asdict
from pathlib import Path
from time import perf_counter

import z3

from .core import query
from .frontend import parse
from .ir import While
from .symbolic import formula, read_spec
from .synthesis import attempt, contract_only, infer


MODES = ("base", "lift", "recover", "balance", "supplied")
SIDES = ("A", "B")


def gate(fn, contracts, timeout_ms):
    """Compare specifications on arbitrary results, never just the output of fn."""
    inputs = {"old_" + p: z3.Int("old_" + p) for p in fn.params}
    env = {**inputs, "result": z3.Int("result")}
    a, b = (formula(c, "requires", inputs) for c in contracts)
    qa, qb = (formula(c, "ensures", env) for c in contracts)
    checks = {}
    for name, violation, expected, rejected in (
        ("domain_xor", z3.Xor(a, b), "unsat", "DOMAIN_DIFFERENCE"),
        ("nonempty", a, "sat", "EMPTY_DOMAIN"),
        ("goal_xor", z3.And(a, z3.Xor(qa, qb)), "unsat", "GOAL_DIFFERENCE"),
    ):
        answer = query(violation, timeout_ms)
        checks[name] = asdict(answer)
        if answer.status in ("timeout", "unknown"):
            return "GATE_INCONCLUSIVE", checks
        if answer.status != expected:
            return rejected, checks
    return "EQUIVALENT", checks


def classify(matrix):
    """Compare each obligation before comparing the two sets of hints."""
    resource = False
    for row in matrix.values():
        a, b = row["A"], row["B"]
        if a["domain"] == "unsat" or b["domain"] == "unsat":
            return "CONFLICT"
        if a["domain"] != "sat" or b["domain"] != "sat":
            resource = True
            continue
        for key in a["checks"]:
            pair = {a["checks"][key], b["checks"][key]}
            if pair == {"sat", "unsat"}:
                return "CONFLICT"
            if pair & {"timeout", "unknown"}:
                resource = True
    if resource:
        return "CHECK_INCONCLUSIVE"
    rows = [matrix[r]["A"]["verdict"] == "PROVED" for r in SIDES]
    if all(rows):
        return "BOTH_TRANSFER"
    if any(rows):
        return "HINT_GAP"
    return "NEITHER_PROVES"


def compare(fn, left, right, *, mode="base", timeout_ms=5000):
    if mode not in MODES or not 1 <= timeout_ms <= 2147483647:
        raise ValueError("比较模式或求解预算无效")
    if not any(isinstance(stmt, While) for stmt in fn.body):
        raise ValueError("交叉验证要求有一个顶层循环")
    specs = [left, right]
    frozen = [contract_only(t) for t in specs]
    contracts = [read_spec(t, False)["contract"] for t in frozen]
    status, checks = gate(fn, contracts, timeout_ms)
    data = dict(function=fn.name, mode=mode, z3=z3.get_version_string(),
                timeout_ms=timeout_ms, gate=checks, status=status,
                contracts=dict(zip(SIDES, contracts)), hints={}, matrix={})
    if status != "EQUIVALENT":
        return data

    # Fix both proposals before any cross-check. Do not let A help generate B.
    for label, spec, original in zip(SIDES, frozen, specs):
        if mode == "supplied":
            hint = read_spec(original, True)["proof"].copy()
            hint.update(log=[], generation_ms=None)
        else:
            start = perf_counter()
            selected, log = infer(fn, spec, timeout_ms, lift=mode == "lift",
                                  recover_div=mode == "recover", balance=mode == "balance")
            hint = dict(invariant=selected.invariant, rank=selected.rank, log=log,
                        generation_ms=round(1000 * (perf_counter() - start), 3))
        data["hints"][label] = hint

    for origin, hint in data["hints"].items():
        row = data["matrix"][origin] = {}
        for target, contract in zip(SIDES, frozen):
            start = perf_counter()
            trial = attempt(fn, contract, hint["invariant"], hint["rank"], timeout_ms)
            report = trial.report
            row[target] = dict(verdict=report.verdict, domain=report.domain.status,
                               checks={k: v.status for k, v in report.checks.items()},
                               detail={k: v.detail for k, v in report.checks.items()
                                       if v.status != "unsat"},
                               partial=report.partial, termination=report.termination,
                               elapsed_ms=round(1000 * (perf_counter() - start), 3))
    data["status"] = classify(data["matrix"])
    return data


MESSAGES = {
    "BOTH_TRANSFER": "两份线索均可跨规约复核",
    "HINT_GAP": "仅一份线索跨两列通过，检查候选来源与搜索预算",
    "NEITHER_PROVES": "两份线索均不足，不能据此断言程序错误",
    "CONFLICT": "等价目标的同一义务出现逻辑冲突，停止使用结果",
    "CHECK_INCONCLUSIVE": "复核有超时或未知，暂不归因",
    "GATE_INCONCLUSIVE": "未能确认规约可比",
    "EMPTY_DOMAIN": "输入域为空，跳过比较",
    "DOMAIN_DIFFERENCE": "两份规约的输入域不同",
    "GOAL_DIFFERENCE": "合法输入下，两份规约允许的结果不同",
}


def export_b(fn, result, path):
    """Reuse A's hints without rewriting B's contract or trusting a matrix flag."""
    if result["status"] not in ("HINT_GAP", "BOTH_TRANSFER"):
        raise ValueError("未确认可迁移，禁止导出")
    if result["matrix"]["A"]["B"]["verdict"] != "PROVED":
        raise ValueError("A 的线索未通过 B 的复核，不能导出")
    contract = "[contract]\n" + "".join(
        f"{k} = {json.dumps(v, ensure_ascii=False)}\n"
        for k, v in result["contracts"]["B"].items()
    )
    hint = result["hints"]["A"]
    trial = attempt(fn, contract, hint["invariant"], hint["rank"], result["timeout_ms"])
    if trial.report.verdict != "PROVED":
        raise ValueError("导出前独立验证失败")
    with path.open("x", encoding="utf-8") as out:
        out.write(trial.text)


def main(argv):
    parser = argparse.ArgumentParser(prog="python -m proof_forge compare")
    parser.add_argument("source", type=Path)
    parser.add_argument("a", type=Path)
    parser.add_argument("b", type=Path)
    parser.add_argument("--mode", choices=MODES, default="base")
    parser.add_argument("--timeout-ms", type=int, default=5000)
    parser.add_argument("--json", type=Path)
    parser.add_argument("--save-b", type=Path, help="把 A 的线索在 B 下重新检查，保存新 TOML")
    args = parser.parse_args(argv)
    try:
        fn = parse(args.source.read_text(encoding="utf-8-sig"))
        result = compare(fn, args.a.read_text(encoding="utf-8-sig"),
                         args.b.read_text(encoding="utf-8-sig"),
                         mode=args.mode, timeout_ms=args.timeout_ms)
        if args.json:
            with args.json.open("x", encoding="utf-8") as out:
                json.dump(result, out, ensure_ascii=False, indent=2)
    except (ValueError, OSError, SyntaxError, RecursionError) as exc:
        print(f"INPUT_ERROR | {exc}")
        return 2
    status = result["status"]
    print(f"{fn.name} | {args.mode} | A={args.a.name} B={args.b.name}")
    if result["matrix"]:
        print("输入域非空且规约等价。行是线索来源，列是复核目标。")
        for origin, row in result["matrix"].items():
            hint = result["hints"][origin]
            print(f"{origin} -> A: {row['A']['verdict']}    B: {row['B']['verdict']}")
            print(f"  I = {hint['invariant']}    V = {hint['rank']}")
    else:
        last = list(result["gate"].values())[-1]
        print("规约检查（并非程序反例）：", last["status"], last["detail"])
    print(status, MESSAGES[status])
    if args.save_b:
        try:
            export_b(fn, result, args.save_b)
        except (ValueError, OSError) as exc:
            print(f"未导出：{exc}")
            return 2
        print("已保存 B 的要求和 A 的线索：", args.save_b)
    if status in ("GATE_INCONCLUSIVE", "CHECK_INCONCLUSIVE"):
        return 1
    return 0 if result["matrix"] and status != "CONFLICT" else 2
