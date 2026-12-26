"""Infer relations on a product of the implementation and reference machines."""
import ast
import json
from itertools import islice, permutations

import z3

from . import affine, provider
from .frontend import condition
from .symbolic import term


def labels(kind, variables, custom=None):
    from .sequence import GAPS
    roles = {"profit": ("历史最低价", "历史最大利润"), "sum": ("前缀和",),
             "nonempty": ("最大非空后缀和", "历史最大非空段和"),
             "maximum": ("前缀最大值",), "segment": ("最大后缀和", "历史最大段和")}
    for key, gap in GAPS.items():
        roles[key] = tuple(f"去掉末尾 {i} 项时的最优值" for i in range(gap, 0, -1)) + ("当前最优值",)
    prefix = "R"
    while any(name.startswith(prefix) for name in variables):
        prefix = "_" + prefix
    descriptions = roles[kind] if custom is None else custom
    return {prefix + str(i): role for i, role in enumerate(descriptions)}


def infer(entry, current, following, domain, names):
    def check(formula):
        solver = z3.Solver()
        solver.set(timeout=400)
        solver.add(formula)
        result = solver.check()
        if result == z3.unknown:
            raise TimeoutError(solver.reason_unknown())
        return solver.model() if result == z3.sat else None

    rows = affine.infer_rows(current, z3.BoolVal(True), entry, domain, following, check)
    return [affine.render(row, tuple(map(z3.Int, names))) for row in rows]


def projections(result, variables, aliases):
    """Reuse unary return expressions as possible decoders for each state."""
    tree = ast.parse(result, mode="eval").body
    used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    if len(used) != 1 or isinstance(tree, ast.Name):
        return
    for keys in islice(permutations(variables, len(aliases)), 32):
        proposal = []
        for alias, name in zip(aliases, keys):
            expr = ast.parse(result, mode="eval").body
            for node in ast.walk(expr):
                if isinstance(node, ast.Name):
                    node.id = name
            proposal.append(f"{alias} == ({ast.unparse(expr)})")
        yield proposal


def parse_rules(rules, names):
    if not isinstance(rules, list) or not 1 <= len(rules) <= 32:
        raise ValueError("需要 1 到 32 条关系")
    parsed = []
    for rule in rules:
        if type(rule) is not str or not 1 <= len(rule) <= 1024:
            raise ValueError("关系格式或长度错误")
        node = ast.parse(rule, mode="eval").body
        parsed.append(condition(node, names))
    return parsed


def holds(parsed, env, aliases, refs):
    scope = {**env, **dict(zip(aliases, refs, strict=True))}
    return z3.And(*(term(expr, scope) for expr in parsed))


def propose(source, description, variables, aliases, info):
    msg = ("Suggest an inductive relation after each processed prefix between Python "
           "accumulators and mathematical reference summaries. Return JSON only, "
           '{"relations":["Python comparison", "..."]}. Use only these accumulator names: '
           + json.dumps(list(variables)) + ". Reference names and meanings: "
           + json.dumps(aliases, ensure_ascii=False) + ". Use integer +,-, constant *, "
           "// and % by positive literals, comparisons, and/or/not. No calls or chained "
           "comparisons. Include any necessary auxiliary facts. Goal: " + description
           + "\nProgram:\n" + ast.unparse(ast.parse(source)))
    try:
        key = provider.configured_key()
        if not key:
            info["proposal_error"] = "没有可用密钥"
            return None
        info["api_calls"] = 1
        reply = provider.request(msg, key, timeout=25)
        info.update(usage=reply.get("usage"), model=reply.get("model"))
        obj = json.loads(reply["content"])
        if isinstance(obj, dict) and set(obj) == {"relations"}:
            return obj["relations"]
    except Exception:
        info["proposal_error"] = "模型请求失败或返回格式错误"
        return None
    info["proposal_error"] = "模型未返回有效关系"
    return None
