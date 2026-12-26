"""Run the built-in tournament demonstration."""
import argparse
import sys

from . import __version__
from .core import verify
from .tournament import tournament


def main():
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding='utf-8')
    if sys.argv[1:2] == ["inspect"]:
        from .inspect_cli import inspect
        return inspect(sys.argv[2:])
    parser = argparse.ArgumentParser(description="Proof Forge | 力扣 1688 手写整数模型",
                                     epilog="Python 前端：python -m proof_forge inspect --help")
    parser.add_argument("--case", choices=["correct", "weak", "flat", "empty"], default="correct")
    parser.add_argument("--timeout-ms", type=int, default=5000, help="每项独立的超时上限")
    parser.add_argument("--verbose", action="store_true", help="显示待证公式")
    args = parser.parse_args()
    if args.timeout_ms <= 0:
        parser.error("--timeout-ms 必须为正整数")
    loop = tournament(args.case)
    report = verify(loop, args.timeout_ms)
    print(f"Proof Forge v{__version__} | LC 1688 | {args.case}")
    print(f"输入域 {loop.pre} : {report.domain.status}")
    if report.domain.status == "unsat":
        print("没有合法输入，拒绝空真证明。")
    elif report.domain.status != "sat":
        print("无法确认输入域非空：", report.domain.detail)
    else:
        print("以下结果针对命题的否定。unsat 表示该项已证。")
        labels = {"init": "初始化", "preserve": "保持性", "exit": "退出正确性",
                  "lower_bound": "度量非负", "decrease": "严格递减"}
        for name, vc in loop.obligations().items():
            check = report.checks[name]
            print(f"  {labels[name]} [{name}]  {check.status}")
            if args.verbose:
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
