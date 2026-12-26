"""Read a source file as text. No import, eval, or exec of user programs."""
import argparse
from pathlib import Path

from .frontend import parse
from .interpreter import StepLimit, run


def inspect(argv):
    parser = argparse.ArgumentParser(prog="python -m proof_forge inspect")
    parser.add_argument("file", type=Path)
    parser.add_argument("--run", type=int, nargs="*", help="按形参顺序提供整数")
    parser.add_argument("--max-iterations", type=int, default=10000)
    args = parser.parse_args(argv)

    def show(line, iteration, state):
        print(f"L{line}  第 {iteration} 轮后  {state}")

    try:
        fn = parse(args.file.read_text(encoding="utf-8-sig"))
        print(fn.listing())
        if args.run is not None:
            result = run(fn, *args.run, max_iterations=args.max_iterations, trace=show)
            print(f"IR 返回值：{result}（单次执行，未做形式化证明）")
        return 0
    except StepLimit as exc:
        print(f"UNKNOWN | {exc}")
        return 1
    except (ValueError, OSError, SyntaxError, RecursionError) as exc:
        print(f"INPUT_ERROR | {exc}")
        return 2
