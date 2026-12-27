"""Offline, user-confirmed specifications. Never infer intent from the solution."""
import argparse
import json
from pathlib import Path
import re
import sys

from .frontend import parse
from .frequency import PRESETS
from .stream import EXAMPLES, Stream
from .sequence import EMPTY, GAPS, GOALS, expected, parse_scan

OPTIONS = {
    "一次买卖股票的最大利润": "profit",
    "最大连续子数组和（非空）": "nonempty",
    "最大连续子数组和（允许空段）": "segment",
    "最大值": "maximum",
    "求和": "sum",
}
OPTIONS.update({f"至少跳过{k}项的最大总和": key for key, k in GAPS.items()})
COMPOSED = dict(EXAMPLES.values())
INTERVAL = {"有序列表首个等于目标的位置": "first_equal",
            "有序列表首个大于等于目标的位置": "lower",
            "有序列表首个大于目标的位置": "upper"}
MENU = [*OPTIONS, "每页 K 条", "每 K 个得 V 分", "除以 K 的余数", "单败淘汰赛场数",
        *PRESETS, *COMPOSED, *INTERVAL]


def ordered_answer(kind, args):
    if (not isinstance(args, list) or len(args) != 2 or not isinstance(args[0], list)
            or len(args[0]) > 64 or type(args[1]) is not int
            or any(type(v) is not int for v in args[0]) or sorted(args[0]) != args[0]):
        raise ValueError("请用 [非降序整数列表,目标整数]，列表最多 64 项")
    xs, target = args
    if kind == "first_equal":
        return xs.index(target) if target in xs else -1
    return sum(v < target if kind == "lower" else v <= target for v in xs)


def choose(examples):
    if examples:
        cases = []
        for example in examples:
            left, _, right = example.partition("=")
            xs, wanted = json.loads(left), json.loads(right)
            if isinstance(xs, list) and xs and isinstance(xs[0], list):
                ordered_answer("lower", xs)
                continue  # candidate-specific validation in preview
            if isinstance(xs, list):
                if len(xs) > 64 or any(type(x) is not int for x in xs) or type(wanted) is not int:
                    raise ValueError("请提供最多 64 个整数和一个整数答案")
                cases.append((xs, wanted))
        if cases:
            possible = [label for label, kind in OPTIONS.items()
                        if all((xs or kind in EMPTY) and expected(kind, xs) == result
                               for xs, result in cases)]
            possible.extend(label for label, rule in PRESETS.items()
                            if all((xs or rule.allows_empty) and rule.expected(xs) == result
                                   for xs, result in cases))
            for label, expression in COMPOSED.items():
                stream = Stream(expression)
                if all(xs and stream.expected(xs) == result for xs, result in cases):
                    possible.append(label)
            if not possible:
                raise ValueError("当前列表目标都与样例冲突，请核对样例或更换目标")
            print("与样例相符的目标（仍需确认）  " + "、".join(possible))
    for i, label in enumerate(MENU, 1):
        print(i, label)
    answer = input("请选择目标编号或输入中文目标：").strip()
    if not answer.isdigit():
        return answer
    if not 1 <= int(answer) <= len(MENU):
        raise ValueError("目标编号超出范围")
    goal = MENU[int(answer)-1]
    for symbol, prompt in (("K", "每组数量或除数"), ("V", "每组得分")):
        if symbol in goal:
            goal = goal.replace(symbol, input(prompt + "：").strip())
    return goal


def draft(source, goal):
    goal = goal.replace(" ", "")
    if goal in INTERVAL:
        from .interval import DESCRIPTIONS, parse as parse_search
        kind = INTERVAL[goal]
        samples = [[[], 3], [[1, 3, 3, 6], 3], [[1, 3], 2], [[1, 3], 5]]
        return (parse_search(source).name, "非降序整数列表，" + DESCRIPTIONS[kind],
                f'[interval]\ngoal = "{kind}"\n', samples, lambda a: ordered_answer(kind, a))
    if goal in COMPOSED:
        name, *_ = parse_scan(source, "compose")
        expression = COMPOSED[goal]
        stream = Stream(expression)

        def composed(xs):
            if type(xs) is not list or len(xs) > 64 or any(type(x) is not int for x in xs):
                raise ValueError("预览样例需要最多 64 项的非空整数列表")
            return stream.expected(xs)

        samples = [[-5, -2], [1, 1, 0, 1], [7, 1, 5, 3], [3]]
        return (name, "非空整数列表，" + goal, "[sequence]\ncompose = " +
                json.dumps(expression) + "\n", samples, composed)
    if goal in PRESETS:
        from .twopass import parse as parse_two
        rule = PRESETS[goal]
        program = parse_two(source, rule)
        samples = [[5], [1, 2], [2, 2, 1], [7, 3, 7, 7], [-1, -1, 4]]
        if rule.allows_empty:
            samples.insert(0, [])

        def count_oracle(xs):
            if type(xs) is not list or len(xs) > 64 or any(type(x) is not int for x in xs):
                raise ValueError("预览样例需要最多 64 项的整数列表")
            return rule.expected(xs)

        return program.name, rule.description, rule.spec(), samples, count_oracle
    kind = OPTIONS.get(goal)
    if kind:
        name, *_ = parse_scan(source, kind)
        samples = [[-5, -2], [7, 1, 5, 3, 6, 4], [5, 2], [3]]
        if kind in GAPS:
            samples = [[-5, -2], [5, 6], [5, 1, 5], [5, 1, 1, 5], [2, 7, 9, 3, 1]]
        if kind in EMPTY:
            samples.insert(0, [])
        def oracle(xs):
            if type(xs) is not list or len(xs) > 64 or any(type(x) is not int for x in xs):
                raise ValueError("预览样例需要整数列表，最多 64 项。证明没有长度限制")
            return expected(kind, xs)
        return name, GOALS[kind], f'[sequence]\ngoal = "{kind}"\n', samples, oracle

    if goal == "最大连续子数组和":
        raise ValueError("请指定最大连续子数组和（非空）或最大连续子数组和（允许空段）。[-5,-2] 分别得到 -2 和 0")
    match = re.fullmatch(r"每页([0-9]+)条|每([0-9]+)个得([0-9]+)分|除以([0-9]+)的余数", goal)
    if not match and goal != "单败淘汰赛场数":
        raise ValueError("目标不在离线菜单中，请选择 " + "、".join(MENU))
    fn = parse(source)
    if len(fn.params) != 1:
        raise ValueError("此向导的整数目标需要一个参数")
    n = "old_" + fn.params[0]
    minimum = 0 if match else 1
    k = int(next(filter(None, match.groups()))) if match else 2
    if k < 1:
        raise ValueError("每组数量或除数必须为正整数")
    if not match:
        expr, calc, desc = f"{n} - 1", lambda x: x - 1, "至少一支队，每场淘汰一队，直到只剩冠军"
    elif match[1]:
        expr, calc = f"({n} + {k-1}) // {k}", lambda x: (x+k-1)//k
        desc = f"非负条数，每页 {k} 条，不满一页也算一页，零条返回零页"
    elif match[2]:
        v = int(match[3])
        expr, calc = f"{v} * ({n} // {k})", lambda x: v * (x//k)
        desc = f"非负数量，每满 {k} 个得 {v} 分，零头不计"
    else:
        expr, calc = f"{n} % {k}", lambda x: x % k
        desc = f"非负整数除以 {k} 的余数"

    def oracle(x):
        if type(x) is not int or x < minimum:
            raise ValueError(f"输入必须是至少为 {minimum} 的整数")
        return calc(x)

    spec = f'[contract]\nrequires = "{n} >= {minimum}"\nensures = "result == {expr}"\n'
    return fn.name, desc, spec, sorted({minimum, k-1, k, k+1}), oracle


def preview(name, description, samples, oracle, examples):
    lines = []
    lines.append("请核对题意  " + description)
    lines.append("以下是题目要求的答案，尚未运行你的解法。")
    for sample in samples:
        args = (f"{sample[0]}, {sample[1]}" if isinstance(sample, list) and sample
                and isinstance(sample[0], list) else str(sample))
        lines.append(f"  {name}({args}) → {oracle(sample)}")
    for example in examples:
        left, _, right = example.partition("=")
        wanted = json.loads(right)
        answer = oracle(json.loads(left))
        if type(wanted) is not int or wanted != answer:
            raise ValueError(f"样例冲突  {example}，所选目标要求 {answer}。请重新选择题意")
        lines.append("样例一致  " + example)
    return "\n".join(lines)


def main(argv):
    parser = argparse.ArgumentParser(prog="python -m proof_forge spec",
                                     description="默认离线，--problem 将题面发给 DeepSeek")
    parser.add_argument("file", type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--problem", help="仅发送题面给 DeepSeek，预览后需交互确认")
    group.add_argument("--goal", help="、".join(MENU))
    parser.add_argument("--out", type=Path)
    parser.add_argument("--example", action="append", default=[], help="可重复，例如 '[7,1,5]=4'")
    parser.add_argument("--confirm", action="store_true", help="明确确认目标并新建文件")
    args = parser.parse_args(argv)
    try:
        source = args.file.read_text(encoding="utf-8-sig")
        goal, examples = args.goal, args.example
        if args.problem is not None:
            from .intent import propose
            if args.confirm:
                raise ValueError("AI 草稿必须先预览，不能使用 --confirm")
            goal, extracted = propose(args.problem)
            examples = examples + extracted
        name, description, spec, samples, oracle = draft(source, goal or choose(examples))
        print(preview(name, description, samples, oracle, examples))
        if args.problem is not None:
            if not sys.stdin.isatty() or input("确认以上题意并保存？[y/N] ").strip().lower() not in ("y", "是"):
                print("仅预览，未写入。AI 草稿必须由本人交互确认。")
                return 0
            args.confirm = True
        else:
            print(spec)
        confirmed = args.confirm or (sys.stdin.isatty() and
                                     input("符合题意并保存？[y/N] ").strip().lower() in ("y", "是"))
        if not confirmed:
            print("仅预览，未写入。核对后可加 --confirm 保存。")
            return 0
        path = args.out or args.file.with_suffix(".toml")
        with path.open("x", encoding="utf8") as out:
            out.write(spec)
        print(f'下一步  python -m proof_forge check "{args.file}" --spec "{path}"')
        return 0
    except FileExistsError:
        print("目标文件已存在，未覆盖。请用 --out 指定新文件。")
    except (OSError, EOFError, ValueError, SyntaxError, RecursionError) as exc:
        print("未生成规约 |", exc)
    return 2
