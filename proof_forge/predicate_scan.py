"""Reduce an early Boolean decision to a stronger first-hit index obligation."""
import ast
import json
import subprocess
import tomllib

from . import first_match
from .position_replay import native
from .sequence import scan_function


def lower(source, positive):
    fn, arr = scan_function(source, parameters=True, returns=("bool",))
    if len(fn.body) < 2 or not isinstance(fn.body[-2], ast.For):
        raise ValueError("需要一次扫描和布尔返回值")
    loop, end = fn.body[-2:]
    returns = [node for node in ast.walk(fn) if isinstance(node, ast.Return)]
    if len(returns) != 2:
        raise ValueError("需要一个命中返回和一个遍历结束返回")
    hit = next(r for r in returns if r is not end)
    if not (isinstance(hit.value, ast.Constant) and hit.value.value is positive
            and isinstance(end.value, ast.Constant) and end.value.value is not positive
            and type(end.value.value) is bool):
        raise ValueError("exists 命中返回 True、未命中返回 False，none 则相反")
    if isinstance(loop.iter, ast.Name) and loop.iter.id == arr and isinstance(loop.target, ast.Name):
        used = {n.id for n in ast.walk(fn) if isinstance(n, ast.Name)}
        used.update(a.arg for a in fn.args.args)
        index = "_position"
        while index in used:
            index += "_"
        loop.iter = ast.Call(ast.Name("enumerate", ast.Load()), [loop.iter], [])
        loop.target = ast.Tuple([ast.Name(index, ast.Store()), loop.target], ast.Store())
    elif (isinstance(loop.target, ast.Tuple) and len(loop.target.elts) == 2
          and isinstance(loop.target.elts[0], ast.Name)):
        index = loop.target.elts[0].id
        # Rebinding the index would destroy the first-hit interpretation.
        if any(isinstance(n, ast.Name) and n.id == index and isinstance(n.ctx, ast.Store)
               for stmt in loop.body for n in ast.walk(stmt)):
            raise ValueError("扫描过程中不能修改下标")
    else:
        raise ValueError("需要直接遍历或 enumerate 扫描")
    hit.value = ast.Name(index, ast.Load())
    end.value = ast.Constant(-1)
    fn.returns = None
    lowered = ast.unparse(ast.fix_missing_locations(fn))
    # Validate the lowered shape before its first possible use in replay.
    first_match.parse(lowered)
    return lowered


def analyze(source, spec, bound):
    data = tomllib.loads(spec)
    cfg = data.get("predicate_scan")
    if (set(data) != {"predicate_scan"} or not isinstance(cfg, dict)
            or set(cfg) != {"when", "result"} or not isinstance(cfg["when"], str)
            or cfg["result"] not in ("exists", "none")):
        raise ValueError("predicate_scan 需要 when 与 result（exists 或 none）")
    positive = cfg["result"] == "exists"
    lowered = lower(source, positive)
    reduced = '[first_match]\nwhen = ' + json.dumps(cfg["when"], ensure_ascii=False)
    info = first_match.analyze(lowered, reduced, bound)
    label = "存在" if positive else "不存在"
    info["contract"]["ensures"] = f"返回是否{label}满足 {cfg['when']} 的位置"
    info["predicate_scan"] = cfg["result"]
    if info["status"] == "PROVED":
        info["proof"] = spec
    elif info["status"] == "DISPROVED":
        # Different earliest indices can still imply identical decisions.
        evidence = info.pop("evidence")
        actual = (evidence["actual"] != -1) == positive
        expected = (evidence["expected"] != -1) == positive
        if actual == expected:
            info.update(status="UNKNOWN", reason="首次命中位置不同，但这个输入的布尔答案相同")
            return info
        try:
            observed = native(source, info["function"], evidence["inputs"])
        except (ValueError, OSError, subprocess.SubprocessError):
            observed = None
        if observed is not actual:
            info.update(status="CHECK_ERROR", reason="原布尔函数重放失败或不一致")
        else:
            info["evidence"] = dict(evidence, actual=actual, expected=expected)
    return info
