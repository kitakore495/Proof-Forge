"""Concrete semantics for the IR, independent of the Python source parser."""
import operator

from .ir import Assign, Branch, Function, While


class StepLimit(RuntimeError):
    """The bounded run was inconclusive."""


OPS = {"min": min, "max": max, "+": operator.add, "-": operator.sub, "*": operator.mul,
       "//": operator.floordiv, "%": operator.mod, "==": operator.eq,
       "!=": operator.ne, "<": operator.lt, "<=": operator.le,
       ">": operator.gt, ">=": operator.ge}


def evaluate(expr, env):
    op, args = expr.op, expr.args
    if op == "var":
        return env[expr.value]
    if op == "int":
        return expr.value
    if op == "select":
        return evaluate(args[1] if evaluate(args[0], env) else args[2], env)
    if op == "and":
        return all(evaluate(arg, env) for arg in args)
    if op == "or":
        return any(evaluate(arg, env) for arg in args)
    if op == "not":
        return not evaluate(args[0], env)
    if op == "-" and len(args) == 1:
        return -evaluate(args[0], env)
    return OPS[op](evaluate(args[0], env), evaluate(args[1], env))


def run(fn: Function, *inputs: int, max_iterations=10000, trace=None) -> int:
    if len(inputs) != len(fn.params) or any(type(x) is not int for x in inputs):
        raise ValueError(f"需要 {len(fn.params)} 个整数参数")
    if type(max_iterations) is not int or max_iterations < 0:
        raise ValueError("循环上限必须是非负整数")
    env = dict(zip(fn.params, inputs))

    def execute(block):
        for stmt in block:
            if isinstance(stmt, Assign):
                env[stmt.target] = evaluate(stmt.value, env)
            elif isinstance(stmt, Branch):
                execute(stmt.yes if evaluate(stmt.condition, env) else stmt.no)
            elif isinstance(stmt, While):
                iterations = 0
                while True:
                    if trace is not None:
                        trace(stmt.line, iterations, env.copy())
                    if not evaluate(stmt.condition, env):
                        break
                    if iterations >= max_iterations:
                        raise StepLimit(f"L{stmt.line}: 已达 {max_iterations} 轮上限，终止性未知")
                    execute(stmt.body)
                    iterations += 1
            else:
                raise TypeError(type(stmt))

    execute(fn.body)
    return evaluate(fn.result, env)
