"""Bounded Houdini-style inference and independent replay of offline proposals."""
import ast
import json
import tomllib
from dataclasses import dataclass, replace
from itertools import combinations, islice
from time import monotonic

import z3

from .core import Loop, Report, verify
from .symbolic import build, formula, read_spec
from .feedback import Session
from .ir import Assign, Branch, While


@dataclass(frozen=True)
class Attempt:
    invariant: str
    rank: str
    text: str
    model: Loop
    report: Report


def contract_only(text):
    """Reconstruct only the trusted contract. Never seed search with supplied proof."""
    sections = tomllib.loads(text)
    data = read_spec(text, "proof" in sections)["contract"]
    return "[contract]\n" + "".join(
        f"{key} = {json.dumps(data[key], ensure_ascii=False)}\n"
        for key in ("requires", "ensures")
    )


def attempt(fn, contract, invariant, rank, timeout_ms, *, session=None):
    text = (contract + "\n[proof]\n"
            + "invariant = " + json.dumps(invariant, ensure_ascii=False) + "\n"
            + "rank = " + json.dumps(rank, ensure_ascii=False) + "\n")
    model = build(fn, text)
    report = verify(model, timeout_ms, vc_solver=session.solve if session else None)
    return Attempt(invariant, rank, text, model, report)


def templates(names, old):
    for x in names:
        yield f"{x} >= 0"
        yield f"{x} >= 1"
        for p in old:
            for op in ("==", "<=", ">="):
                yield f"{x} {op} {p}"
    for x, y in combinations(names, 2):
        yield f"{x} <= {y}"
        yield f"{y} <= {x}"
        for p in old:
            yield f"{x} + {y} == {p}"
            yield f"{x} - {y} == {p}"
            yield f"{y} - {x} == {p}"


def remaining_work(contract, names, old):
    """Lift a unary quotient f(input) into done + f(remaining) == f(input)."""
    target = tomllib.loads(contract)["contract"]["ensures"]
    root = ast.parse(target.strip(), mode="eval").body
    for expr in ast.walk(root):
        if not isinstance(expr, ast.BinOp) or not isinstance(expr.op, ast.FloorDiv):
            continue
        refs = {n.id for n in ast.walk(expr) if isinstance(n, ast.Name)}
        if len(refs) != 1 or not refs.issubset(old):
            continue
        for remaining in names:
            # Replace the sole referenced input structurally, never by substring.
            copy = ast.parse(ast.unparse(expr), mode="eval").body
            for node in ast.walk(copy):
                if isinstance(node, ast.Name):
                    node.id = remaining
            for done in names:
                if done != remaining:
                    yield f"{done} + ({ast.unparse(copy)}) == ({ast.unparse(expr)})"


def constants(block):
    def visit(expr):
        if expr.op == "int" and expr.value > 1:
            yield expr.value
        for child in expr.args:
            yield from visit(child)

    for stmt in block:
        if isinstance(stmt, Assign):
            yield from visit(stmt.value)
        elif isinstance(stmt, Branch):
            yield from visit(stmt.condition)
            yield from constants(stmt.yes)
            yield from constants(stmt.no)
        elif isinstance(stmt, While):
            yield from visit(stmt.condition)
            yield from constants(stmt.body)


def recover(fn, contract, model, check):
    """Only use a guessed quotient after proving equivalence for all results."""
    old = {s.decl().name(): s for s in model.inputs}
    env = {**old, "result": z3.Int("result")}
    original = tomllib.loads(contract)["contract"]
    goal = formula(original, "ensures", env)
    for divisor in islice(dict.fromkeys(constants(fn.body)), 4):
        for name in islice(old, 4):
            for bias in (divisor - 1, 0):
                text = f"result == ({name} + {bias}) // {divisor}"
                guess = formula({"ensures": text}, "ensures", env)
                if check(z3.And(model.pre, z3.Xor(goal, guess))) is None:
                    return text
    return None


def balances(fn, model):
    """Conserved signed changes for pairs with constant or frozen entry values."""
    changes = []
    for x, start in zip(model.state, model.init, strict=True):
        start = z3.simplify(start)
        if z3.is_int_value(start) or any(start.eq(p) for p in model.inputs):
            changes.append(f"({x.decl().name()} - ({start}))")
    for scale in islice(dict.fromkeys([1, *constants(fn.body)]), 4):
        for x, y in combinations(changes, 2):
            for sign in ("+", "-"):
                yield f"{x} {sign} {scale} * {y} == 0"
                if scale != 1:
                    yield f"{y} {sign} {scale} * {x} == 0"


def ranks(names, old):
    yield from names
    for x in names:
        yield f"-{x}"
        for y in (*names, *old):
            if y != x:
                yield f"{y} - {x}"
                if y in old:
                    yield f"{x} - {y}"


def eliminate(model, pool, check, log):
    """Remove every conjunct falsified by a common initialization or step model."""
    for phase in ("init", "preserve"):
        removed = 0
        while pool:
            formulas = list(pool.values())
            if phase == "init":
                assumptions = model.pre
                values = model.init
            else:
                assumptions = z3.And(model.pre, model.guard, *formulas)
                values = model.step
            substitutions = tuple(zip(model.state, values, strict=True))
            targets = {k: z3.substitute(v, *substitutions) for k, v in pool.items()}
            witness = check(z3.And(assumptions, z3.Not(z3.And(*targets.values()))))
            if witness is None:
                break
            failed = [k for k, v in targets.items()
                      if z3.is_false(witness.eval(v, model_completion=True))]
            if not failed:
                raise RuntimeError("反模型未违反任何候选子句")
            for k in failed:
                del pool[k]
            removed += len(failed)
        log.append(f"{phase}: 删除 {removed} 条，剩余 {len(pool)} 条")


class BudgetStop(Exception):
    pass


def infer(fn, text, timeout_ms=5000, *, lift=False, recover_div=False, balance=False, affine=False):
    contract = contract_only(text)
    seed = attempt(fn, contract, "0 == 0", "0", timeout_ms)
    if seed.report.domain.status != "sat":
        return seed, ["输入域未确认非空，跳过搜索"]
    model = seed.model
    env = {s.decl().name(): s for s in model.inputs + model.state}
    names = tuple(s.decl().name() for s in model.state)
    old = tuple(s.decl().name() for s in model.inputs)
    log = []
    deadline = monotonic() + timeout_ms / 1000
    calls = 0

    def check(bad):
        nonlocal calls
        left = int((deadline - monotonic()) * 1000)
        if left <= 0:
            raise BudgetStop("timeout")
        # Branch merges contain If terms outside pure difference logic.
        solver = z3.Then("simplify", "solve-eqs", "smt").solver()
        solver.set(timeout=left)
        solver.add(bad)
        calls += 1
        result = solver.check()
        if result == z3.unknown:
            raise BudgetStop(solver.reason_unknown())
        return solver.model() if result == z3.sat else None

    rank = "0"
    pool = {}
    try:
        hints = contract
        if recover_div:
            equivalent = recover(fn, contract, model, check)
            if equivalent:
                log.append(f"已证等价（只用于猜测）：{equivalent}")
                hints = '[contract]\nensures = ' + json.dumps(equivalent)
            else:
                log.append("未恢复等价整除式，沿用原规约生成候选")
        extras = []
        if lift or recover_div:
            extras = list(dict.fromkeys(islice(remaining_work(hints, names, old), 16)))
        if balance:
            extras.extend(islice(balances(fn, model), 32))
        if affine:
            from .affine import loop_candidates
            if len(model.state + model.inputs) > 32:
                log.append("仿射推断超过 32 个变量，退回基础模板")
            else:
                extras.extend(loop_candidates(model, check))
                log.append("仿射等式：" + ("；".join(extras) or "未找到"))
        base = list(islice(templates(names, old), 64 - len(extras)))
        pool = {s: formula({"invariant": s}, "invariant", env) for s in base + extras}
        log.append(f"模板池：{len(pool)} 条（上限 64，扩展 {len(extras)} 条）")
        eliminate(model, pool, check, log)
        active = z3.And(model.pre, model.guard, *pool.values())
        for candidate in islice(ranks(names, old), 32):
            value = formula({"rank": candidate}, "rank", env)
            nxt = z3.substitute(value, *zip(model.state, model.step, strict=True))
            if check(z3.And(active, z3.Or(value < 0, nxt >= value))) is None:
                rank = candidate
                break
        else:
            log.append("未找到度量，保留 0 供独立检查")

        # Greedily drop a clause only when all five obligations still hold.
        # This is order-dependent and need not produce a shortest proof.
        rank_expr = formula({"rank": rank}, "rank", env)

        def sufficient(clauses):
            invariant = z3.And(*clauses) if clauses else z3.BoolVal(True)
            trial = replace(model, invariant=invariant, rank=rank_expr)
            return check(z3.Not(z3.And(*trial.obligations().values()))) is None

        if sufficient(list(pool.values())):
            before = len(pool)
            for name in list(pool):
                if sufficient([v for k, v in pool.items() if k != name]):
                    del pool[name]
            log.append(f"复核精简：{before} 条 → {len(pool)} 条")
    except BudgetStop as exc:
        log.append(f"搜索中止：{exc}，复核当前候选")
    log.append(f"模板筛选求解次数：{calls}")
    # ALWAYS reparse and recheck the entire conjunction and rank from scratch.
    return attempt(fn, contract, " and ".join(pool) or "0 == 0", rank, timeout_ms), log


def offline(fn, text, raw, timeout_ms=5000, *, session=None):
    session = session if session is not None else Session()
    if session.rounds or session.samples:
        raise ValueError("每次候选搜索需要独立会话")
    contract = contract_only(text)
    proposals = json.loads(raw)
    if not isinstance(proposals, list) or not 1 <= len(proposals) <= 32:
        raise ValueError("需要含 1 至 32 个候选的 JSON 数组")
    log = []
    best = None
    for i, item in enumerate(proposals, 1):
        if (not isinstance(item, dict) or set(item) != {"invariant", "rank"}
                or any(not isinstance(v, str) or not 0 < len(v.strip()) <= 2048
                       for v in item.values())):
            log.append(f"#{i} 拒绝：只允许 invariant 和 rank 两个非空短字符串")
            continue
        try:
            current = attempt(fn, contract, item["invariant"], item["rank"], timeout_ms,
                              session=session)
        except (ValueError, RecursionError) as exc:
            log.append(f"#{i} 拒绝：{exc}")
            continue
        session.record(i, current)
        report = current.report
        failures = [f"{k}={v.status} {v.detail}" for k, v in report.checks.items()
                    if v.status != "unsat"]
        log.append(f"#{i} {report.verdict} " + " | ".join(failures))
        if report.verdict == "PROVED" or report.domain.status != "sat":
            return current, log
        if best is None or (report.partial, report.termination) > (
                best.report.partial, best.report.termination):
            best = current
    if best is None:
        raise ValueError("没有可检查的候选：" + " | ".join(log))
    return best, log
