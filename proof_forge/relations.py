"""Infer relations on a product of the implementation and reference machines."""
import ast
import json
from itertools import combinations, islice, permutations
from time import monotonic

import z3

from . import affine, provider
from .frontend import condition, integer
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


def envelopes(variables, aliases):
    """Represent piecewise extrema in the ordinary relation language."""
    for ref in aliases:
        for name in variables:
            yield f"{ref} == {name}"
    for ref in aliases:
        pairs = [(ref, a, b) for a, b in combinations([*variables, "0"], 2)]
        pairs.extend((name, ref, "0") for name in variables)
        for out, a, b in pairs:
            for op in (">=", "<="):
                yield (f"{out} {op} {a} and {out} {op} {b} and "
                       f"({out} == {a} or {out} == {b})")


def features(raw, variables):
    """Validated accumulator expressions, without access to reference states."""
    if not isinstance(raw, list) or not 1 <= len(raw) <= 12:
        raise ValueError("需要 1 至 12 个候选表达式")
    out = []
    for text in raw:
        if type(text) is not str or not 1 <= len(text) <= 160:
            raise ValueError("表达式格式或长度错误")
        node = ast.parse(text.strip(), mode="eval").body
        integer(node, set(variables))
        if not any(isinstance(n, ast.Name) for n in ast.walk(node)):
            raise ValueError("表达式必须使用累加器")
        canonical = ast.unparse(node)
        if canonical not in out and canonical not in variables:
            out.append(canonical)
    return out


def feature_rules(variables, aliases, atoms):
    # Keep expressions parenthesized even when they contain unary operators.
    extra = [f"({x})" for x in atoms]
    for expr in extra:
        yield f"{expr} == 0"
    yield from envelopes([*variables, *extra], aliases)


def prune(variables, aliases, entry, current, following, domain, *, atoms=None, stats=None):
    """Houdini elimination. Surviving hypotheses still need all three VCs."""
    candidates = (envelopes(variables, aliases) if atoms is None
                  else feature_rules(variables, aliases, atoms))
    rules = [r for r in islice(candidates, 96 if atoms is None else 512) if len(r) <= 1024]
    if stats is not None:
        stats.update(tested=len(rules), incomplete=False)
    names = set(variables) | set(aliases)
    expressions = [parse_rules([r], names)[0] for r in rules]
    def terms(pair):
        env, ref = pair
        scope = {**env, **dict(zip(aliases, ref, strict=True))}
        return [term(expr, scope) for expr in expressions]

    start, before, after = map(terms, (entry, current, following))
    keep = list(range(len(rules)))
    end = monotonic() + (0.8 if atoms is None else 2.0)
    for step, targets in enumerate((start, after)):
        while keep:
            ms = int((end - monotonic()) * 1000)
            if ms < 1:
                if stats is not None:
                    stats["incomplete"] = True
                return []
            solver = z3.Solver()
            solver.set(timeout=ms)
            if step:
                solver.add(domain, *(before[i] for i in keep))
            solver.add(z3.Not(z3.And(*(targets[i] for i in keep))))
            status = solver.check()
            if status == z3.unsat:
                break
            if status != z3.sat:
                if stats is not None:
                    stats["incomplete"] = True
                return []
            model = solver.model()
            keep = [i for i in keep if z3.is_true(model.eval(targets[i], model_completion=True))]
    # Drop redundant descriptions, preferring plain equalities. A timeout
    # here only retains extra rules. The caller checks the resulting set.
    for i in reversed(keep.copy()):
        ms = int((end - monotonic()) * 1000)
        if ms < 1 or len(keep) == 1:
            break
        solver = z3.Solver()
        solver.set(timeout=ms)
        solver.add(domain, z3.Not(before[i]), *(before[j] for j in keep if j != i))
        if solver.check() == z3.unsat:
            keep.remove(i)
    return [rules[i] for i in keep[:32]]


def relation_prompt(source, description, variables, aliases):
    return ("Suggest an inductive relation after each processed prefix between Python "
           "accumulators and mathematical reference summaries. Return JSON only, "
           '{"relations":["Python comparison", "..."]}. Use only these accumulator names: '
           + json.dumps(list(variables)) + ". Reference names and meanings: "
           + json.dumps(aliases, ensure_ascii=False) + ". Use integer +,-, constant *, "
           "// and % by positive literals, comparisons, and/or/not. No calls or chained "
           "comparisons. Include any necessary auxiliary facts. Goal: " + description
           + "\nProgram:\n" + ast.unparse(ast.parse(source)))



def feature_prompt(source, description, variables, aliases):
    return ('Suggest up to 6 short integer expressions over accumulators after each '
               'prefix. Decode hidden summaries, offsets, clipped quantities, or residues '
               'that stay zero. A checker will try equality to a reference, zero, and '
               'min/max combinations. Do not give comparisons or reference names in the '
               'expressions. Use only +, -, constant *, // and % by positive literals. '
               'No calls. Return JSON only: {"features":["expression", "..."]}. '
               'Accumulators: ' + json.dumps(list(variables)) + '. Reference meanings: '
               + json.dumps(aliases, ensure_ascii=False) + '. Goal: ' + description
               + '\nProgram:\n' + ast.unparse(ast.parse(source)))


def propose(source, description, variables, aliases, info, *, expressions=False):
    prompt = feature_prompt if expressions else relation_prompt
    msg = prompt(source, description, variables, aliases)
    try:
        key = provider.configured_key()
        if not key:
            info["proposal_error"] = "没有可用密钥"
            return None
        info["api_calls"] = 1
        reply = provider.request(msg, key, timeout=25)
        info.update(usage=reply.get("usage"), model=reply.get("model"))
        obj = json.loads(reply["content"])
        field = "features" if expressions else "relations"
        if isinstance(obj, dict) and set(obj) == {field}:
            return obj[field]
    except Exception:
        info["proposal_error"] = "模型请求失败或返回格式错误"
        return None
    info["proposal_error"] = "模型未返回有效关系"
    return None
