"""Translate structured integer IR to a straight-line goal or a loop model."""
import ast
import operator
import tomllib

import z3

from .core import Direct, Loop
from .frontend import condition, integer
from .interpreter import OPS
from .ir import Assign, Branch, Function, While


# Z3's / on Int terms is integer division. The frontend requires positive divisors.
SYMBOLIC = {**OPS, "select": z3.If, "min": lambda a, b: z3.If(a <= b, a, b),
            "max": lambda a, b: z3.If(a >= b, a, b), "//": operator.truediv, "and": z3.And, "or": z3.Or, "not": z3.Not}


def term(expr, env):
    if expr.op == "var":
        return env[expr.value]
    if expr.op == "int":
        return z3.IntVal(expr.value)
    args = [term(part, env) for part in expr.args]
    if expr.op == "-" and len(args) == 1:
        return -args[0]
    return SYMBOLIC[expr.op](*args)


def execute(block, incoming):
    """Compute expressions over incoming symbols without modifying the caller."""
    env = incoming.copy()
    for stmt in block:
        if isinstance(stmt, Assign):
            env[stmt.target] = term(stmt.value, env)
        elif isinstance(stmt, Branch):
            test = term(stmt.condition, env)
            yes = execute(stmt.yes, env)
            no = execute(stmt.no, env)
            env = {k: yes[k] if z3.eq(yes[k], no[k]) else z3.If(test, yes[k], no[k])
                   for k in yes if k in no}
        else:
            raise ValueError("符号执行块不能含循环")
    return env


def read_spec(text, has_loop):
    data = tomllib.loads(text)
    fields = {"contract": {"requires", "ensures"}}
    if has_loop:
        fields["proof"] = {"invariant", "rank"}
    if set(data) != set(fields):
        raise ValueError("规约需要且仅允许 " + ", ".join(fields))
    for section, expected in fields.items():
        group = data[section]
        if not isinstance(group, dict) or set(group) != expected:
            raise ValueError(f"[{section}] 需要且仅允许 {sorted(expected)}")
        if any(not isinstance(s, str) or not s.strip() for s in group.values()):
            raise ValueError(f"[{section}] 需要非空表达式字符串")
    return data


def formula(group, key, env):
    try:
        node = ast.parse(group[key].strip(), mode="eval").body
        parse_expr = integer if key == "rank" else condition
        return term(parse_expr(node, set(env)), env)
    except (ValueError, SyntaxError) as exc:
        raise ValueError(f"{key}: {exc}") from exc


def build(fn: Function, spec_text: str) -> Loop | Direct:
    """Pre/post see only frozen arguments (plus result for post)."""
    index = next((i for i, s in enumerate(fn.body) if isinstance(s, While)), None)
    spec = read_spec(spec_text, index is not None)
    old = {"old_" + p: z3.Int("old_" + p) for p in fn.params}
    entry = {p: old["old_" + p] for p in fn.params}
    pre = formula(spec["contract"], "requires", old)

    def post(env):
        result = term(fn.result, env)
        return formula(spec["contract"], "ensures", {**old, "result": result})

    if index is None:
        return Direct(pre, post(execute(fn.body, entry)))

    loop = fn.body[index]
    init = execute(fn.body[:index], entry)
    if set(init) & old.keys():
        raise ValueError("循环头变量与 old_ 原始参数快照重名")
    head = {name: z3.Int(name) for name in init}
    after = execute(loop.body, head)
    exit_env = execute(fn.body[index + 1:], head)
    proof_env = {**old, **head}
    return Loop(
        inputs=tuple(old.values()), state=tuple(head.values()), pre=pre,
        init=tuple(init.values()), guard=term(loop.condition, head),
        step=tuple(after[k] for k in head), post=post(exit_env),
        invariant=formula(spec["proof"], "invariant", proof_env),
        rank=formula(spec["proof"], "rank", proof_env),
    )
