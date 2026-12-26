"""Lower a deliberately small Python subset. Never import or execute the file."""
import ast

from .ir import Assign, Branch, Expr, Function, While


class Unsupported(ValueError):
    def __init__(self, node, reason):
        self.line = getattr(node, "lineno", None) or 1
        super().__init__(f"L{self.line}: {reason}")


ARITH = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.FloorDiv: "//", ast.Mod: "%"}
CMP = {ast.Eq: "==", ast.NotEq: "!=", ast.Lt: "<", ast.LtE: "<=",
       ast.Gt: ">", ast.GtE: ">="}


def binary(node, left, right):
    op = ARITH.get(type(node.op))
    if not op:
        raise Unsupported(node, "不支持该算术运算")
    if op == "*" and left.op != "int" and right.op != "int":
        raise Unsupported(node, "乘法至少一边必须是整数常量")
    if op in ("//", "%") and (right.op != "int" or right.value <= 0):
        raise Unsupported(node, "除数必须是正整数常量")
    return Expr(node.lineno, op, (left, right))


def integer(node, defined):
    if isinstance(node, ast.Name):
        if node.id not in defined:
            raise Unsupported(node, f"{node.id} 可能尚未赋值")
        return Expr(node.lineno, "var", value=node.id)
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return Expr(node.lineno, "int", value=node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        arg = integer(node.operand, defined)
        if isinstance(node.op, ast.UAdd):
            return arg
        if arg.op == "int":
            return Expr(node.lineno, "int", value=-arg.value)
        return Expr(node.lineno, "-", (arg,))
    if isinstance(node, ast.BinOp):
        return binary(node, integer(node.left, defined), integer(node.right, defined))
    raise Unsupported(node, f"需要整数表达式，遇到 {type(node).__name__}")


def condition(node, defined):
    if isinstance(node, ast.Compare) and len(node.ops) == 1:
        op = CMP.get(type(node.ops[0]))
        if op:
            return Expr(node.lineno, op, (integer(node.left, defined),
                                          integer(node.comparators[0], defined)))
    if isinstance(node, ast.BoolOp):
        op = "and" if isinstance(node.op, ast.And) else "or"
        return Expr(node.lineno, op, tuple(condition(x, defined) for x in node.values))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return Expr(node.lineno, "not", (condition(node.operand, defined),))
    raise Unsupported(node, "条件仅支持单次整数比较及 and/or/not 组合")


def block(nodes, incoming, *, top=False):
    defined = set(incoming)
    out = []
    seen_loop = False
    for node in nodes:
        if isinstance(node, (ast.Assign, ast.AugAssign)):
            if isinstance(node, ast.Assign) and len(node.targets) != 1:
                raise Unsupported(node, "只允许单目标赋值")
            target = node.targets[0] if isinstance(node, ast.Assign) else node.target
            if not isinstance(target, ast.Name):
                raise Unsupported(node, "赋值目标必须是变量名")
            value = integer(node.value, defined)
            if isinstance(node, ast.AugAssign):
                value = binary(node, integer(target, defined), value)
            out.append(Assign(node.lineno, target.id, value))
            defined.add(target.id)
        elif isinstance(node, ast.If):
            test = condition(node.test, defined)
            yes, after_yes = block(node.body, defined)
            no, after_no = block(node.orelse, defined)
            out.append(Branch(node.lineno, test, yes, no))
            defined = after_yes & after_no
        elif isinstance(node, ast.While):
            if not top or seen_loop or node.orelse:
                raise Unsupported(node, "只允许一个函数顶层 while，不能带 else")
            seen_loop = True
            test = condition(node.test, defined)
            body, _ = block(node.body, defined)
            # Zero iterations are possible, so the body establishes no new names here.
            out.append(While(node.lineno, test, body))
        else:
            raise Unsupported(node, f"不支持语句 {type(node).__name__}")
    return tuple(out), defined


def parse(source: str) -> Function:
    try:
        tree = ast.parse(source)
        # Enforce compiler-only restrictions without executing the resulting code.
        compile(tree, "<input>", "exec")
    except SyntaxError as exc:
        raise Unsupported(exc, exc.msg) from exc
    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef):
        raise Unsupported(tree.body[0] if tree.body else tree, "文件必须只含一个普通函数")
    fn = tree.body[0]
    args = fn.args
    if (fn.decorator_list or getattr(fn, "type_params", ()) or args.posonlyargs
            or args.vararg or args.kwonlyargs or args.kwarg or args.defaults):
        raise Unsupported(fn, "仅支持无装饰器、无默认值的普通位置参数")
    for ann in [fn.returns, *(a.annotation for a in args.args)]:
        if ann is not None and not (isinstance(ann, ast.Name) and ann.id == "int"):
            raise Unsupported(ann, "仅支持 int 注解")
    params = tuple(a.arg for a in args.args)
    last = fn.body[-1]
    if not isinstance(last, ast.Return) or last.value is None:
        raise Unsupported(last, "函数末尾必须返回整数")
    body, defined = block(fn.body[:-1], params, top=True)
    return Function(fn.name, params, body, integer(last.value, defined), last.lineno)
