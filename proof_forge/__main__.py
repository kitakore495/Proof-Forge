"""Inspect IR, verify source with a contract, or run the original demonstration."""
import argparse
import json
from dataclasses import asdict
import sys
from pathlib import Path

from . import __version__
from .core import verify
from .tournament import tournament


def verify_file(argv):
    from .counterexample import diagnose
    from .feedback import Session, describe
    from .repair import STRATEGIES, repair
    from .frontend import parse
    from .symbolic import build
    from .core import Loop

    parser = argparse.ArgumentParser(prog="python -m proof_forge verify")
    parser.add_argument("file", type=Path)
    parser.add_argument("--spec", type=Path, help="默认读取同名 .toml")
    parser.add_argument("--timeout-ms", type=int, default=5000)
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--bound", type=int, default=8, help="最大循环轮数")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--proof-only", action="store_true", help="关闭搜索与原程序重放")
    mode.add_argument("--replay", type=int, nargs="*", help="按形参顺序重放整数输入")
    search = parser.add_mutually_exclusive_group()
    search.add_argument("--auto", action="store_true", help="用整数模板合成证明线索")
    search.add_argument("--candidates", type=Path, help="复核离线 JSON 候选")
    search.add_argument("--repair", choices=STRATEGIES,
                        help="部分正确性已证时修订终止性证明")
    parser.add_argument("--rounds", type=int, choices=[1, 2, 3])
    parser.add_argument("--save-proof", type=Path, help="把已证候选另存为新 TOML 文件")
    extension = parser.add_mutually_exclusive_group()
    extension.add_argument("--affine", action="store_true", help="推断整数变量之间的仿射等式")
    extension.add_argument("--balance", action="store_true", help="搜索成对变量的变化量守恒式")
    extension.add_argument("--lift-div", action="store_true", help="从目标整除式猜测剩余工作量")
    extension.add_argument("--recover-div", action="store_true", help="验证等价整除表达式并生成候选")
    parser.add_argument("--reuse-failures", action="store_true", help="在本批候选内复用局部反模型")
    parser.add_argument("--feedback", type=Path, help="另存结构化检查反馈 JSON")
    args = parser.parse_args(argv)
    if (args.lift_div or args.recover_div or args.balance or args.affine) and not args.auto:
        parser.error("模板扩展需要 --auto")
    if args.reuse_failures and not args.candidates:
        parser.error("--reuse-failures 需要 --candidates")
    session = Session(reuse=args.reuse_failures)
    if args.rounds and not args.repair:
        parser.error("--rounds 需要 --repair")
    if args.repair and args.bound > 64:
        parser.error("--repair 的 --bound 最大为 64")
    if args.save_proof and not (args.auto or args.candidates or args.repair):
        parser.error("--save-proof 需要 --auto、--candidates 或 --repair")
    if not 0 < args.timeout_ms <= 2147483647:
        parser.error("超时需为 1 到 2147483647 毫秒")
    if not 0 <= args.bound <= 1000:
        parser.error("循环轮数上限应在 0 到 1000 之间")
    spec = args.spec or args.file.with_suffix(".toml")
    try:
        source = args.file.read_text(encoding="utf-8-sig")
        contract = spec.read_text(encoding="utf-8-sig")
        fn = parse(source)
        chosen = None
        repair_log = None
        if args.auto or args.candidates or args.repair:
            from .ir import While
            from .synthesis import infer, offline
            if not any(isinstance(s, While) for s in fn.body):
                raise ValueError("无循环函数无需合成，请直接使用 verify")
            if args.repair:
                chosen, repair_log = repair(fn, contract, strategy=args.repair, steps=args.bound,
                                            rounds=args.rounds or 2, timeout_ms=args.timeout_ms)
                log = []
            elif args.auto:
                chosen, log = infer(fn, contract, args.timeout_ms, lift=args.lift_div,
                                    recover_div=args.recover_div, balance=args.balance,
                                    affine=args.affine)
            else:
                raw = args.candidates.read_text(encoding="utf-8-sig")
                chosen, log = offline(fn, contract, raw, args.timeout_ms, session=session)
            contract, model, report = chosen.text, chosen.model, chosen.report
        else:
            model = build(fn, contract)
            report = verify(model, args.timeout_ms)
        evidence = None if args.proof_only else diagnose(
            source, contract, fn, model, report, bound=args.bound, timeout_ms=args.timeout_ms,
            inputs=None if args.replay is None else tuple(args.replay))
    except (ValueError, SyntaxError, OSError, RecursionError) as exc:
        print(f"INPUT_ERROR | {exc}")
        return 2
    print(f"Proof Forge v{__version__} | {fn.name} | {spec.name}")
    if args.candidates:
        print(f"候选验证义务：实际求解 {session.calls} 次，局部反模型命中 {session.hits} 次")
    if args.feedback:
        payload = {
            "function": fn.name, "version": __version__,
            "proof_verdict": report.verdict, "domain": asdict(report.domain),
            "selected_failures": describe(model, report),
            "diagnosis": asdict(evidence) if evidence else None,
            "repair": repair_log, "offline_rounds": session.rounds,
            "offline_vc_queries": session.calls, "offline_vc_hits": session.hits,
        }
        try:
            with args.feedback.open("x", encoding="utf-8") as output:
                json.dump(payload, output, ensure_ascii=False, indent=2)
        except OSError as exc:
            print("反馈保存失败：", exc)
            return 2
        print("已保存结构化反馈：", args.feedback)
    if chosen is not None:
        if repair_log:
            print("终止性修订：", args.repair, "初始结论：", repair_log["original"])
            if repair_log["probe"]:
                print("度量诊断（只针对证明线索）：", repair_log["probe"])
            for i, event in enumerate(repair_log["rounds"], 1):
                print(f"  第 {i} 轮：{event['action']} -> {event.get('outcome', 'INCONCLUSIVE')}")
            print("停止原因：", repair_log["stop"], repair_log.get("reason", ""))
        else:
            print("模板合成" if args.auto else "离线候选复查", "（忽略原有 proof）")
        for event in log:
            print(" ", event)
        print("本次复核的不变量：", chosen.invariant)
        print("本次复核的度量：", chosen.rank)
        if (args.save_proof and report.verdict == "PROVED"
                and (evidence is None or evidence.status == "MATCH")):
            try:
                with args.save_proof.open("x", encoding="utf-8") as output:
                    output.write(chosen.text)
            except OSError as exc:
                print("保存失败：", exc)
                return 2
            print("已保存可重新验证的规约与线索：", args.save_proof)
    if args.verbose:
        print(fn.listing())
        if isinstance(model, Loop):
            for var, start, nxt in zip(model.state, model.init, model.step):
                print(f"  {var} 初值：{start}    下一轮：{nxt}")
            print("循环条件：", model.guard)
            print("不变量：", model.invariant)
            print("度量：", model.rank)
    print("代入返回值后的目标：", model.post)
    return display(model, report, args.verbose, evidence)


def main():
    if sys.argv[1:] == ["--version"]:
        print(f"Proof Forge v{__version__}")
        return 0
    if sys.argv[1:2] == ["gui"]:
        from .desktop import main as desktop
        return desktop()
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding='utf-8')
    if sys.argv[1:2] == ["spec"]:
        from .wizard import main as draft
        return draft(sys.argv[2:])
    if sys.argv[1:2] == ["check"]:
        from .check_cli import main as check_main
        return check_main(sys.argv[2:])
    if sys.argv[1:2] == ["compare"]:
        from .crosscheck import main as compare_main
        return compare_main(sys.argv[2:])
    if sys.argv[1:2] == ["verify"]:
        return verify_file(sys.argv[2:])
    if sys.argv[1:2] == ["inspect"]:
        from .inspect_cli import inspect
        return inspect(sys.argv[2:])
    parser = argparse.ArgumentParser(description="Proof Forge | 先用 python -m proof_forge spec 文件.py 生成规约，再用 python -m proof_forge check 文件.py。无参数运行力扣 1688 演示",
                                     epilog="交叉验证：compare --help | 源码验证：verify --help | 查看 IR：inspect --help")
    parser.add_argument("--case", choices=["correct", "weak", "flat", "empty"], default="correct")
    parser.add_argument("--timeout-ms", type=int, default=5000, help="每项独立的超时上限")
    parser.add_argument("--verbose", action="store_true", help="显示待证公式")
    args = parser.parse_args()
    if args.timeout_ms <= 0:
        parser.error("--timeout-ms 必须为正整数")
    loop = tournament(args.case)
    report = verify(loop, args.timeout_ms)
    print(f"Proof Forge v{__version__} | LC 1688 | {args.case}")
    return display(loop, report, args.verbose)


HINTS = {
    "init": "初始状态未被候选不变量覆盖",
    "preserve": "候选不变量无法保持，请检查转移和不变量",
    "exit": "退出条件与不变量不足以推出目标",
    "lower_bound": "度量可能为负",
    "decrease": "度量未必严格下降",
    "return": "返回条件出现反模型",
}


def display(loop, report, verbose, evidence=None):
    print(f"输入域 {loop.pre} : {report.domain.status}")
    if report.domain.status == "unsat":
        print("没有合法输入，拒绝空真证明。")
    elif report.domain.status != "sat":
        print("无法确认输入域非空：", report.domain.detail)
    else:
        print("以下结果针对命题的否定。unsat 表示该项已证。")
        labels = {"return": "返回正确性", "init": "初始化", "preserve": "保持性", "exit": "退出正确性",
                  "lower_bound": "度量非负", "decrease": "严格递减"}
        for name, vc in loop.obligations().items():
            check = report.checks[name]
            print(f"  {labels[name]} [{name}]  {check.status}")
            if verbose:
                print("    待证：", vc)
            if check.status == "sat":
                print("   ", HINTS[name])
                print("    局部反模型（未确认程序错误）：", check.detail)
            elif check.detail:
                print("    求解器原因：", check.detail)
        print("部分正确性：", "已证" if report.partial else "未证")
        print("终止性：", "已证" if report.termination else "未证")
    if evidence is not None:
        print("反例诊断：", evidence.status, evidence.detail)
        if evidence.status in ("SEARCH_UNKNOWN", "SEARCH_TIMEOUT"):
            print(f"搜索停在第 {evidence.depth} 轮，该深度尚未判定。")
        if evidence.status == "NO_WITNESS":
            print(f"0 到 {evidence.depth} 轮内未找到违反规约的输入，不能据此证明正确。")
        if evidence.status in ("MATCH", "VIOLATION"):
            print("重放参数：", evidence.inputs, "循环轮数：", evidence.depth)
            for i, state in enumerate(evidence.states):
                print(f"  第 {i} 轮后：{state}")
            print("Python 与 IR 返回值：", evidence.actual)
            if evidence.expected is not None:
                print("规约期望：", evidence.expected)
            if evidence.status == "VIOLATION":
                print("结论： DISPROVED")
                return 3
            print("该输入满足规约，单次重放不增加证明保证。")
        elif evidence.status in ("MODEL_MISMATCH", "OUTSIDE_DOMAIN", "REPLAY_ERROR"):
            print("检查异常或输入不合法，不发布验证结论。")
            return 2
        elif evidence.status in ("REPLAY_TIMEOUT", "REPLAY_LIMIT"):
            print("重放未完成，无法据此判断不终止。")
            print("结论： UNKNOWN")
            return 1
    print("结论：", report.verdict)
    return {"PROVED": 0, "UNKNOWN": 1, "INVALID_SPEC": 2}[report.verdict]


if __name__ == "__main__":
    sys.exit(main())
