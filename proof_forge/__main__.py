"""Inspect IR, verify source with a contract, or run the original demonstration."""
import argparse
import sys
from pathlib import Path

from . import __version__
from .core import verify
from .tournament import tournament


def verify_file(argv):
    from .frontend import parse
    from .symbolic import build
    from .core import Loop

    parser = argparse.ArgumentParser(prog="python -m proof_forge verify")
    parser.add_argument("file", type=Path)
    parser.add_argument("--spec", type=Path, help="默认读取同名 .toml")
    parser.add_argument("--timeout-ms", type=int, default=5000)
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)
    if not 0 < args.timeout_ms <= 2147483647:
        parser.error("超时需为 1 到 2147483647 毫秒")
    spec = args.spec or args.file.with_suffix(".toml")
    try:
        fn = parse(args.file.read_text(encoding="utf-8-sig"))
        model = build(fn, spec.read_text(encoding="utf-8-sig"))
        report = verify(model, args.timeout_ms)
    except (ValueError, SyntaxError, OSError, RecursionError) as exc:
        print(f"INPUT_ERROR | {exc}")
        return 2
    print(f"Proof Forge v{__version__} | {fn.name} | {spec.name}")
    if args.verbose:
        print(fn.listing())
        if isinstance(model, Loop):
            for var, start, nxt in zip(model.state, model.init, model.step):
                print(f"  {var} 初值：{start}    下一轮：{nxt}")
            print("循环条件：", model.guard)
            print("不变量：", model.invariant)
            print("度量：", model.rank)
    print("代入返回值后的目标：", model.post)
    return display(model, report, args.verbose)


def main():
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding='utf-8')
    if sys.argv[1:2] == ["verify"]:
        return verify_file(sys.argv[2:])
    if sys.argv[1:2] == ["inspect"]:
        from .inspect_cli import inspect
        return inspect(sys.argv[2:])
    parser = argparse.ArgumentParser(description="Proof Forge | 力扣 1688 手写整数模型",
                                     epilog="源码验证：verify --help | 查看 IR：inspect --help")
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


def display(loop, report, verbose):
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
                print("    局部反模型（未确认程序错误）：", check.detail)
            elif check.detail:
                print("    求解器原因：", check.detail)
        print("部分正确性：", "已证" if report.partial else "未证")
        print("终止性：", "已证" if report.termination else "未证")
    print("结论：", report.verdict)
    return {"PROVED": 0, "UNKNOWN": 1, "INVALID_SPEC": 2}[report.verdict]


if __name__ == "__main__":
    sys.exit(main())
