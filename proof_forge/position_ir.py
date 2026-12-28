"""Strict lowering of single-pass position maps. Source and goal are independent."""
import ast
from dataclasses import dataclass
import tomllib

from .frontend import condition, integer
from .ir import Expr
from .sequence import scan_function

FIELDS = {"left", "right", "i", "j"}
SAVED = "@saved"  # not a Python identifier


@dataclass(frozen=True)
class Probe:
    lookup: Expr | None
    guard: Expr | None


@dataclass(frozen=True)
class Scan:
    name: str
    args: tuple[str, ...]
    index: str
    item: str
    aliases: tuple[tuple[str, Expr], ...]
    probes: tuple[Probe, ...]
    positive: bool
    allow_same: bool
    pair: tuple[Expr, ...]
    key: Expr
    value: Expr
    keep: bool
    goal: Expr
    description: str


def contract(spec, params):
    data = tomllib.loads(spec)
    cfg = data.get("positions")
    if set(data) != {"positions"} or not isinstance(cfg, dict) or set(cfg) - {"allow_same"} != {"when", "result"}:
        raise ValueError("positions 需要 when 和 result，可选 allow_same")
    kind, text = cfg["result"], cfg["when"]
    allow = cfg.get("allow_same", False)
    if type(allow) is not bool or (kind == "pair" and allow):
        raise ValueError("allow_same 为布尔值，pair 仅允许不同下标")
    if kind not in ("pair", "exists", "none") or not isinstance(text, str):
        raise ValueError("result 为 pair、exists 或 none，when 为匹配条件")
    if FIELDS.intersection(params):
        raise ValueError("外部参数名与规约字段 i、j、left、right 冲突")
    pred = condition(ast.parse(text.strip(), mode="eval").body, FIELDS | set(params))
    desc = "返回任一匹配的 [i, j]，无解返回 []" if kind == "pair" else "返回是否存在匹配的布尔值"
    if kind == "none":
        desc = "返回是否没有匹配的布尔值"
    order = "≤" if allow else "<"
    return kind, allow, pred, f"0 ≤ i {order} j < 列表长度，left、right 为对应元素，要求 {text}。{desc}。"


def named(node, name):
    return isinstance(node, ast.Name) and node.id == name


def membership(node, op, table):
    if not (isinstance(node, ast.Compare) and len(node.ops) == 1
            and isinstance(node.ops[0], op) and named(node.comparators[0], table)):
        raise ValueError("需先检查键是否在位置字典中")
    return node.left


def same(a, b):
    return ast.dump(a) == ast.dump(b)


def parse(source, spec):
    fn, arr = scan_function(source, parameters=True, returns=("list[int]", "bool"))
    args = tuple(a.arg for a in fn.args.args)
    kind, allow, goal, desc = contract(spec, args[1:])
    if len(fn.body) != 3:
        raise ValueError("需要空字典、一次 enumerate 扫描和无解返回")
    init, loop, end = fn.body
    if not (isinstance(init, ast.Assign) and len(init.targets) == 1
            and isinstance(init.targets[0], ast.Name)
            and isinstance(init.value, ast.Dict) and not init.value.keys):
        raise ValueError("需要独立的空字典初始化")
    table = init.targets[0].id
    if not (isinstance(loop, ast.For) and not loop.orelse
            and isinstance(loop.iter, ast.Call) and named(loop.iter.func, "enumerate")
            and not loop.iter.keywords and len(loop.iter.args) == 1 and named(loop.iter.args[0], arr)
            and isinstance(loop.target, ast.Tuple) and len(loop.target.elts) == 2
            and all(isinstance(n, ast.Name) for n in loop.target.elts) and len(loop.body) >= 2):
        raise ValueError("需要 for 下标, 元素 in enumerate(列表)")
    idx, item = (n.id for n in loop.target.elts)
    if len(set((*args, table, idx, item))) != len(args)+3 or "enumerate" in (
            {fn.name, *args} | {n.id for n in ast.walk(fn) if isinstance(n, ast.Name)
                                and isinstance(n.ctx, ast.Store)}):
        raise ValueError("扫描变量冲突或 enumerate 被遮蔽")
    names = {idx, item, *args[1:]}
    aliases = []
    for node in loop.body[:-2]:
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id not in names | {table, arr}):
            raise ValueError("查询前只允许给新的局部变量赋整数表达式")
        name = node.targets[0].id
        aliases.append((name, integer(node.value, names)))
        names.add(name)

    hit, write = loop.body[-2:]
    if not (isinstance(hit, ast.If) and not hit.orelse and len(hit.body) == 1
            and isinstance(hit.body[0], ast.Return)):
        raise ValueError("需要命中后直接返回")
    ret = hit.body[0].value
    branches = (hit.test.values if isinstance(hit.test, ast.BoolOp)
                and isinstance(hit.test.op, ast.Or) else [hit.test])
    if kind == "pair" and len(branches) != 1:
        raise ValueError("返回下标时需要一次受保护的查询")
    probes = []
    for branch in branches:
        tests = (branch.values if isinstance(branch, ast.BoolOp)
                 and isinstance(branch.op, ast.And) else [branch])
        if not (isinstance(tests[0], ast.Compare) and isinstance(tests[0].ops[0], ast.In)):
            if kind == "pair":
                raise ValueError("返回下标前需检查键存在")
            probes.append(Probe(None, condition(branch, names)))
            continue
        read = membership(tests[0], ast.In, table)
        lookup = integer(read, names)

        class Reads(ast.NodeTransformer):
            def visit_Subscript(self, node):
                if not named(node.value, table) or not same(node.slice, read):
                    raise ValueError("仅允许读取已经检查存在的同一键")
                return ast.copy_location(ast.Name(SAVED, ast.Load()), node)

        guard = None
        if len(tests) > 1:
            tail = tests[1] if len(tests) == 2 else ast.copy_location(
                ast.BoolOp(ast.And(), tests[1:]), branch)
            guard = condition(Reads().visit(tail), names | {SAVED})
        probes.append(Probe(lookup, guard))
    if kind == "pair":
        if not (isinstance(ret, ast.List) and len(ret.elts) == 2
                and isinstance(end.value, ast.List) and not end.value.elts):
            raise ValueError("pair 需命中返回两个下标的列表，无解返回 []")
        pair = tuple(integer(Reads().visit(x), names | {SAVED}) for x in ret.elts)
    else:
        if not (isinstance(ret, ast.Constant) and ret.value is (kind == "exists")
                and isinstance(end.value, ast.Constant) and end.value.value is (kind == "none")):
            raise ValueError("布尔返回值与 exists 或 none 不匹配")
        pair = ()

    keep = isinstance(write, ast.If)
    if keep:
        if write.orelse or len(write.body) != 1:
            raise ValueError("保留首次位置时只允许一次写入")
        missing = membership(write.test, ast.NotIn, table)
        write = write.body[0]
    if not (isinstance(write, ast.Assign) and len(write.targets) == 1
            and isinstance(write.targets[0], ast.Subscript) and named(write.targets[0].value, table)):
        raise ValueError("每轮末尾需要一次位置写入")
    sub = write.targets[0].slice
    if keep and not same(missing, sub):
        raise ValueError("缺失检查和写入键必须相同")
    return Scan(fn.name, args, idx, item, tuple(aliases), tuple(probes), kind != "none", allow, pair,
                integer(sub, names), integer(write.value, names), keep, goal, desc)
