"""Bounded, offline-by-default check command."""
import argparse
import ast
import json
import os
from pathlib import Path
import subprocess
import sys
import tomllib
from time import monotonic

import z3

from . import __version__, recheck
from .pipeline import analyze


CODES = {"PROVED": 0, "UNKNOWN": 1, "INVALID_SPEC": 2, "CHECK_ERROR": 2,
         "INPUT_ERROR": 2, "DISPROVED": 3}
LABELS = {"compose": "反模型引导的组合归纳", "direct": "直接验证", "supplied": "手写线索", "affine": "仿射等式",
          "recover_div": "整除恢复", "balance": "变化量", "base": "基础模板",
          "lift": "剩余工作量", "stride": "固定步长", "template": "模板补强",
          "rank": "修订度量", "deepseek": "DeepSeek", "replay": "反例搜索"}
ADVICE = {
    "init": "候选遗漏了合法初态，请检查初值和不变量。",
    "preserve": "执行一步后不变量可能失效，请对照更新顺序和边界。",
    "exit": "退出时推不出目标，请检查循环变量与原输入之间缺少的关系。",
    "lower_bound": "度量在循环执行前可能为负，请补充下界或换一个度量。",
    "decrease": "度量可能没有严格减少，请检查每个分支是否都在推进。",
    "return": "返回值可能违反规约，请检查重放信息。",
}


def worker():
    def send(result, final=False):
        print(json.dumps(dict(final=final, data=result)), flush=True)

    try:
        job = json.load(sys.stdin.buffer)
        data = tomllib.loads(job["spec"])
        original_spec = job["spec"]
        if job["deepseek"] == "features" and set(data) != {"sequence"}:
            raise ValueError("表达式提议仅支持列表前缀规约，未发送解答")
        raw = job.pop("recheck", None)
        if raw is not None:
            if job["deepseek"] or job["candidates"] is not None:
                raise ValueError("复查不接受外部候选")
            archive = recheck.load_report(job["source"], original_spec, raw)
            if "contract" in data:
                result = recheck.integer_report(job["source"], original_spec, archive,
                                                min(5000, job["budget_ms"]))
                send(result, True)
                return
            job["spec"] = recheck.sequence_spec(original_spec, archive)
            job["bound"] = 0
        if "interval" in data:
            from .interval import analyze as analyze_interval
            if job["deepseek"] or job["candidates"] is not None:
                raise ValueError("有序区间仅支持本地证明，未发送解答")
            bound = 8 if job["bound"] is None else job["bound"]
            result = analyze_interval(job["source"], job["spec"], bound)
        elif "first_match" in data or "count_match" in data or "counts" in data:
            from .first_match import analyze as analyze_first
            if job["deepseek"] or job["candidates"] is not None:
                raise ValueError("下标扫描仅支持本地证明，未发送解答")
            bound = 8 if job["bound"] is None else job["bound"]
            result = analyze_first(job["source"], job["spec"], bound)
        elif "predicate_scan" in data:
            from .predicate_scan import analyze as analyze_predicate
            if job["deepseek"] or job["candidates"] is not None:
                raise ValueError("布尔扫描使用本地归纳，未发送解答")
            result = analyze_predicate(job["source"], job["spec"], 8 if job["bound"] is None else job["bound"])
        elif "positions" in data:
            from .positions import analyze as analyze_positions
            if job["deepseek"] or job["candidates"] is not None:
                raise ValueError("配对验证使用本地求证，未发送解答")
            result = analyze_positions(job["source"], job["spec"], 8 if job["bound"] is None else job["bound"])
        elif "pairs" in data:
            from .pairs import analyze as analyze_pairs
            if job["deepseek"] or job["candidates"] is not None:
                raise ValueError("配对计数仅支持本地证明，未发送解答")
            result = analyze_pairs(job["source"], job["spec"], 8 if job["bound"] is None else job["bound"])
        elif "frequency" in data:
            from .twopass import analyze as analyze_two
            if job["deepseek"] or job["candidates"] is not None:
                raise ValueError("两轮统计仅支持本地证明，未发送解答")
            bound = 8 if job["bound"] is None else job["bound"]
            result = analyze_two(job["source"], job["spec"], bound)
        elif "sequence" in data:
            from .sequence import analyze_scan
            bound = 8 if job["bound"] is None else job["bound"]
            result = analyze_scan(job["source"], job["spec"], bound,
                                  mode="recheck" if raw is not None else "ranges",
                                  deepseek=job["deepseek"],
                                  candidates=job["candidates"])
        else:
            result = analyze(**job, progress=send)
        result.update(version=__version__, identity=recheck.identity(job["source"], original_spec))
        if raw is not None and result["status"] == "PROVED":
            result.update(rechecked="list", replay_kind=(
                "relations" if "sequence" in data else "target"))
    except (ValueError, SyntaxError, RecursionError, KeyError, IndexError, AttributeError, TypeError) as exc:
        result = dict(status="INPUT_ERROR", reason=str(exc))
    except z3.Z3Exception:
        result = dict(status="CHECK_ERROR", reason="Z3 无法完成检查")
    send(result, True)


def bounded(job):
    # A single deadline covers startup, repeated solver calls, replay and optional HTTP.
    start = monotonic()
    env = os.environ.copy()
    env.pop("GEMINI_API_KEY", None)
    if not job["deepseek"]:
        env.pop("DEEPSEEK_API_KEY", None)
    try:
        p = subprocess.run([sys.executable, "-m", "proof_forge.check_cli"],
                           input=json.dumps(job).encode(), capture_output=True,
                           env=env, timeout=job["budget_ms"] / 1000)
        if p.returncode:
            return dict(status="CHECK_ERROR", worker_exit_code=p.returncode,
                        reason=f"验证进程异常退出，退出码 {p.returncode}")
        last = json.loads(p.stdout.splitlines()[-1])
        if not last["final"]:
            return dict(status="CHECK_ERROR", reason="验证报告不完整")
        result = last["data"]
    except subprocess.TimeoutExpired as exc:
        result = dict(steps=[], budget_ms=job["budget_ms"])
        for line in reversed((exc.stdout or b"").splitlines()):
            try:
                result = json.loads(line)["data"]
                break
            except (ValueError, KeyError):
                continue
        result.update(status="UNKNOWN", timeout=True)
        result.pop("proof", None)
    result["elapsed_ms"] = round((monotonic() - start) * 1000)
    return result


def explain(data):
    status = data["status"]
    selected = data.get("selected")
    evidence = data.get("evidence") or {}
    lines = [f"{data.get('function', 'Proof Forge')} | {status} | {data.get('elapsed_ms', 0)} ms"]
    if "reason" in data:
        lines.append(data["reason"])
    if data.get("timeout"):
        lines.append("总时间预算耗尽，未完成检查。可提高 --budget-ms。")
    elif status == "INVALID_SPEC":
        lines.append("不存在满足前置条件的输入，请检查 requires。")
    elif status == "DISPROVED" and evidence.get("status") == "INDEX_ERROR":
        args = ", ".join(map(str, evidence["inputs"]))
        lines.append(f"已重放 {data['function']}({args})，退出后访问越界，Python 抛出 IndexError。")
    elif status == "DISPROVED":
        args = ", ".join(map(str, evidence["inputs"]))
        lines.append(f"已重放 {data['function']}({args})，Python 和中间表示均返回 {evidence['actual']}。")
        lines.append("违反要求 " + data["contract"]["ensures"])
        if evidence["expected"] is not None:
            lines.append(f"规约期望 {evidence['expected']}，执行循环 {evidence['depth']} 轮。")
        elif data.get("positions"):
            lines.append(f"所有合法下标对 {evidence['valid_pairs']}，没有时应返回 []。")
    elif data.get("nested") and status in ("PROVED", "UNKNOWN"):
        lines.append(data["contract"]["ensures"])
        if status == "PROVED":
            lines.append("已证下标安全、命中有效和配对覆盖。两层有限枚举均终止。")
        else:
            lines.append(f"未完成配对验证 {data['checks']}，局部状态不等于真实反例。")
            if data.get("search_inconclusive"):
                lines.append("部分反例搜索未完成。")
    elif data.get("positions") and status in ("PROVED", "UNKNOWN"):
        lines.append(data["contract"]["ensures"])
        if status == "PROVED":
            if "local" in data["steps"][0]:
                lines.append("任意位置不足以排除局部漏解状态，已用写入顺序加强归纳。")
            label = {"any": "任意", "first": "最早", "last": "最近"}[data["policy"]]
            lines.append(f"已证{label}历史位置关系、命中有效、继续时不漏解。有限扫描必终止。")
        else:
            for step in data["steps"]:
                name, state = list(step["checks"].items())[-1]
                lines.append(f"{step['method']}  {name} 未证  {state} {step.get('reason', '')}")
                if step.get("order_insufficient"):
                    lines.append("同一局部反模型仍满足位置顺序约束，不能据此认定程序有错。")
            lines.append(f"未确认程序错误，反例搜索长度上限 {data['search_limit']}。")
            if data.get("search_inconclusive"):
                lines.append("部分反例搜索未完成。")
    elif status == "CHECK_ERROR" and evidence:
        lines.append("重放异常，停止判断。 " + evidence["status"] + " " + evidence["detail"])
    elif data.get("interval") and status in ("PROVED", "UNKNOWN"):
        lines.append(data["contract"]["ensures"])
        if status == "PROVED":
            p = data["interval_proof"]
            right = p["right"] + (" + 1" if p["shift"] else "")
            lines.append(f"0 ≤ {p['left']} ≤ 分界点 ≤ {right} ≤ 列表长度。")
            lines.append("下标安全、区间保持、宽度严格递减及最终返回均已证。")
        else:
            p = max(data["attempts"], key=lambda a: len(a["checks"]))
            lines.append(f"未证条件 {p['failed']}，局部状态不能直接判作程序错误。")
            if data.get("index_warning"):
                lines.append("观察到非标准下标，未确认 Python 错误。")
            if data.get("repeated_state"):
                lines.append("观察到重复状态，终止未证。")
    elif (data.get("first_match") or data.get("count_match")) and status in ("PROVED", "UNKNOWN"):
        lines.append(data["contract"]["ensures"])
        lines.append("终止已证，按下标顺序遍历有限列表。")
        if status == "PROVED":
            if data.get("predicate_scan"):
                lines.append("首次命中时机与规约一致，命中和遍历结束时的布尔返回均已核对。")
            elif data.get("counts"):
                lines.append("逐项归纳已证，返回值等于各命中计数的指定组合。")
            elif data.get("count_match"):
                lines.append("逐项归纳已证，最终结果等于所有命中位置的数量 @hits。")
            else:
                lines.append("每次继续都已排除当前位置，因此命中时没有更早的答案，遍历完则无解。")
            for label, detail in data.get("observations", {}).items():
                lines.append(f"{label} 表示{detail}。")
            lines.extend(data["relations"])
        else:
            lines.append(f"未证义务 {data.get('failed', 'infer')}，检查结果 {data['checks']}。")
            if data["min_length"] > data["search_limit"]:
                lines.append("反例上限小于最短合法长度，未搜索。")
            else:
                lines.append(f"长度 {data['search_limit']} 以内未确认真实反例。")
    elif data.get("pairs") and status in ("PROVED", "UNKNOWN"):
        lines.append(data["contract"]["ensures"])
        if status == "PROVED":
            lines.append(f"{data['table']} 保存每个整数键的历史出现次数，{data['mapping'][0]} 保存配对数。")
            if len(data["mapping"]) == 2:
                lines.append(f"{data['mapping'][1]} 保存当前前缀和。")
            lines.append("已证明初始状态、每轮频次和计数更新、返回值。有限列表逐项扫描保证终止。")
        else:
            lines.append(f"当前状态对应关系未证，长度 {data['search_limit']} 以内未重放错误。")
    elif data.get("frequency") and status in ("PROVED", "UNKNOWN"):
        lines.append(data["contract"]["ensures"])
        lines.append("终止已证，两次顺序遍历同一有限列表。")
        if status == "PROVED":
            proof = data["selected_passes"]
            if proof["principle"] == "coverage":
                lines.append(f"第一轮  已证任何达到严格门槛的值都等于 {proof['key']}。"
                             f"首轮辅助量 @weight 对应 {proof['weight']}，比例 {proof['scale']}。")
            else:
                lines.append(f"第一轮  已证 {proof['key']} 等于目标统计量。")
            if proof["lengths"]:
                lines.append("已证首轮结束时等于列表长度  " + "，".join(proof["lengths"]))
            lines.append("第二轮  " + "，".join(proof["relations"]))
            if "membership" in proof:
                exc = proof["membership"]["exception"]
                extra = "" if exc is None else f"，或等于 {exc}"
                lines.append(f"精化已证，非空前缀的 {proof['key']} 来自已读元素{extra}。")
                for name, view in proof["membership"].get("views", {}).items():
                    if name in proof["membership"]["tracked"]:
                        a, b = view["scale"], view["offset"]
                        lines.append(f"已验证来源表达式  ({name} - ({b})) * {1 if a > 0 else -1} // {abs(a)}")
                pair = proof.get("pair_search", {})
                if pair.get("status") == "witness":
                    lines.append(f"两组输入 {pair['reachable_input']} 和 {pair['other_input']} 均正确。"
                                 "仅移用中间状态会出错，详见 JSON。")
            lines.append("@key 为首轮选值，@total 为总长，@hits 为匹配次数，@size 为已处理长度。")
            lines.append("跨轮衔接、计数保持与最终返回均已证，适用任意合法长度。")
        else:
            lines.append("第一轮已证，未完成第二轮或返回值证明。" if data.get("selection_proved")
                         else "第一轮未能证明选择条件。")
            if data.get("truncated"):
                lines.append("已达到状态映射尝试上限。")
            if any(a.get("pair_search", {}).get("status") == "witness" for a in data["attempts"]):
                lines.append("已找到一对状态，仅补充首轮标量和长度的条件不足。"
                             "假想后续出错，未确认原程序错误。详见 JSON。")
            if data.get("search_inconclusive") or any(
                    s not in ("sat", "unsat") for a in data["attempts"]
                    for trial in [a, *a.get("refinements", [])] for s in trial["checks"].values()):
                lines.append("部分求解未完成。")
            lines.append(f"反例搜索长度上限 {data['search_limit']}，证据不足。")
    elif data.get("sequence") and status in ("PROVED", "UNKNOWN"):
        lines.append(data["contract"]["ensures"])
        lines.append("终止已证，有限列表每轮消耗一个元素。")
        if "feature_search" in data:
            search = data["feature_search"]
            lines.append(f"候选表达式生成了 {search['tested']} 条待筛选关系。")
            if search["incomplete"]:
                lines.append("表达式筛选未完成，不能断言候选不足。")
        if status == "PROVED":
            methods = {"features": "候选表达式归纳", "envelope": "前缀极值关系筛选", "finite": "有限集合实验", "ranges": "归纳范围推断", "direct": "变量匹配", "affine": "仿射关系", "projection": "返回表达式",
                       "deepseek": "DeepSeek 提议", "offline": "离线关系", "supplied": "已保存关系"}
            lines.append("证明线索  " + methods[data["method"]])
            lines.append("前缀不变量  " + "，".join(data["relations"]))
            lines.append("统计量  " + "，".join(f"{k} = {v}" for k, v in data["roles"].items()))
            lines.append("初始、保持、返回均已证。任意合法长度下等价于目标递推。")
        else:
            if not data.get("replay_failed"):
                lines.append(f"未证明状态对应关系，反例搜索长度上限 {data['search_limit']}。")
            if data.get("ranges", {}).get("skipped"):
                lines.append("范围分析未完成  " + data["ranges"]["skipped"])
            if data.get("search_inconclusive") or any(
                    s["status"] in ("unknown", "timeout") for s in data["steps"]):
                lines.append("部分求解未完成。")
    elif selected:
        method = " + ".join(LABELS.get(k, k) for k in selected["method"].split("+"))
        lines.append("采用线索  " + method)
        if selected["invariant"]:
            inv = ast.unparse(ast.parse(selected["invariant"].strip(), mode="eval"))
            lines.extend(["不变量  " + inv, "终止度量  " + selected["rank"]])
        lines.append("功能  " + ("已证" if selected["partial"] else "未证") +
                     "    终止  " + ("已证" if selected["termination"] else "未证"))
        if status == "PROVED":
            lines.append("所有满足前置条件的整数输入均符合该规约。")
        else:
            if selected["domain"] != "sat":
                lines.append("输入域检查未完成，无法确认存在合法输入。")
            for f in selected["failures"]:
                if f["status"] != "sat":
                    lines.append(f"{f['obligation']} 求解未决  {f['status']}")
                    continue
                lines.append(ADVICE[f["obligation"]])
                if "before" in f:
                    lines.append(f"局部反模型（未确认可达）  {f['inputs']}  {f['before']}")
            if evidence.get("status") == "NO_WITNESS":
                lines.append(f"至多 {evidence['depth']} 轮未找到真实错误，仍不能据此证明正确。")
            elif evidence:
                lines.append("反例检查未完成  " + evidence["status"])
    if data.get("rechecked") == "integer":
        lines.append(f"离线复查  输入域 {data['domain']}，验证条件 {data['checks']}")
        if "minimum" in data:
            lines.append(f"已复核最少补充 {data['minimum']} 条（固定基础、度量和报告候选集合）。")
    elif data.get("rechecked") == "exhausted":
        lines.append(f"已复核候选集合不足。固定基础与度量，{data['pool_size']} 条候选的任何组合都无法完成证明。")
        if data.get("conflict_size"):
            lines.append(f"已复核 {data['conflict_size']} 条局部条件构成的不可删冲突及每条的删除见证。")
        lines.append("程序正确性仍未决，其他线索可能有效。")
    elif data.get("rechecked") == "list":
        lines.append("已逐项验证归档前缀关系，未搜索替代证明。" if data.get("replay_kind") == "relations"
                     else "已核对归档目标并按原规约重新求证，未核验原搜索路径。")
    trace = data.get("composition")
    if trace and status == "PROVED" and trace["outcome"] == "minimum":
        lines.append(f"固定基础与度量，从 {len(trace['pool'])} 条候选中最少补充 {len(trace['chosen'])} 条。")
        for i in trace["chosen"]:
            item = trace["pool"][i]
            lines.append(f"  [{item['origin']}] {item['text']}")
    elif trace and status == "UNKNOWN":
        lines.append({"exhausted": "固定基础与度量下，当前候选的任何合取都不足以证明。",
                      "round_limit": "组合搜索达到轮次上限。",
                      "solver_unknown": "组合搜索的求解结果未决。"}.get(trace["outcome"], "组合未决。"))
        if trace.get("conflict"):
            ids = trace["conflict"]["indices"]
            kinds = [trace["samples"][i]["obligation"] for i in ids]
            lines.append(f"{len(trace['samples'])} 条记录中有一组 {len(ids)} 条的不可删冲突"
                         f"（{', '.join(kinds)}）。局部状态不保证可达。")
    if "boundary" in data:
        stats = data["boundary"]
        lines.append(f"边界探测  {stats['tried']} 个合法输入，{stats['limited']} 个达到轮数上限。")
        if data.get("search") == "boundary" and status == "DISPROVED":
            lines.append("反例来自边界探测，已通过原程序重放。")
    for step in data.get("steps", []):
        if step["status"] in ("INVALID", "NO_KEY", "CONFIG_ERROR", "PROVIDER_ERROR"):
            reason = step.get("reason", "")
            lines.append(f"{step['method']}  {step['status']} {reason}，外部候选不可用。")
    if data.get("proposal_error"):
        lines.append(data["proposal_error"])
    if data.get("api_calls"):
        lines.append("DeepSeek 请求 1 次，token 用量 " +
                     str((data.get("usage") or {}).get("total_tokens", "未返回")))
    return "\n".join(lines)


def main(argv):
    parser = argparse.ArgumentParser(prog="python -m proof_forge check",
                                     description="一键验证整数函数或列表扫描，默认离线。")
    parser.add_argument("file", type=Path)
    parser.add_argument("--spec", type=Path, help="默认同名 .toml")
    parser.add_argument("--bound", type=int, default=None, help="显式指定固定搜索上限，关闭自动边界探测")
    parser.add_argument("--budget-ms", type=int, default=15000, help="总检查预算，默认 15000 毫秒")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--candidates", type=Path, help="本地方法未证时尝试离线候选 JSON")
    group.add_argument("--deepseek-features", action="store_const", const="features",
                       dest="deepseek", default=False,
                       help="列表前缀验证未决时向 DeepSeek 请求表达式，至多一次付费请求")
    group.add_argument("--deepseek", action="store_true",
                       help="本地未证时允许向 DeepSeek 发送程序和规约，至多一次付费请求")
    group.add_argument("--recheck", type=Path, help="按当前源码与原始规约复查 v4 获证或候选耗尽报告")
    parser.add_argument("--classic", action="store_true", help="停用 v4 整数循环组合搜索，用于对照")
    parser.add_argument("--html", type=Path, help="输出可离线阅读的证明笔记")
    parser.add_argument("--json", type=Path, help="把检查过程写入新 JSON 文件")
    parser.add_argument("--save-proof", type=Path, help="仅在证明通过时写入新 TOML 文件")
    args = parser.parse_args(argv)
    if (args.bound is not None and not 0 <= args.bound <= 1000) or not 1 <= args.budget_ms <= 3600000:
        parser.error("要求 0 ≤ bound ≤ 1000 且 1 ≤ budget-ms ≤ 3600000")
    try:
        if args.recheck and (args.save_proof or args.classic):
            raise ValueError("复查不能同时使用 --save-proof 或 --classic")
        outputs = [p.resolve() for p in (args.json, args.save_proof, args.html) if p]
        if len(outputs) != len(set(outputs)) or any(p.exists() for p in outputs):
            raise ValueError("输出路径必须不同，且不能覆盖已有文件")
        spec = args.spec or args.file.with_suffix(".toml")
        if not spec.is_file():
            raise ValueError(f"找不到 {spec}。请提供同名 TOML 或 --spec，也可以先运行 python -m proof_forge spec '{args.file}'。")
        job = dict(source=args.file.read_text(encoding="utf-8-sig"),
                   spec=spec.read_text(encoding="utf-8-sig"), bound=args.bound,
                   budget_ms=args.budget_ms, deepseek=args.deepseek, classic=args.classic,
                   recheck=args.recheck.read_text(encoding="utf-8-sig") if args.recheck else None,
                   candidates=args.candidates.read_text(encoding="utf-8-sig") if args.candidates else None)
        data = bounded(job)
        print(explain(data))
        if args.html:
            from .notebook import render
            with args.html.open("x", encoding="utf8") as out:
                out.write(render(data, explain(data)))
            print("证明笔记  " + str(args.html))
        if args.json:
            with args.json.open("x", encoding="utf8") as out:
                json.dump(data, out, ensure_ascii=False, indent=2)
            print("报告  " + str(args.json))
        if args.save_proof and data["status"] == "PROVED":
            with args.save_proof.open("x", encoding="utf8") as out:
                out.write(data["proof"])
            is_list = any(data.get(k) for k in ("sequence", "pairs", "positions", "frequency", "first_match", "count_match", "interval"))
            print(("列表规约（用 check 重新归纳）  " if is_list else "证明线索  ") + str(args.save_proof))
        return CODES[data["status"]]
    except (ValueError, OSError) as exc:
        print("INPUT_ERROR |", exc)
        return 2


if __name__ == "__main__":
    worker()
