"""Typed compositions over nonempty finite integer streams.

Each node denotes a sequence, not a scalar aggregate over the entire input.
Child nodes advance first, so a parent sees the current inclusive prefix.
"""
import ast
import operator

import z3


POINT = {"+": operator.add, "-": operator.sub, "neg": operator.neg,
         "==": operator.eq, "!=": operator.ne, ">": operator.gt, ">=": operator.ge,
         "<": operator.lt, "<=": operator.le}
COMPARISONS = {ast.Eq: "==", ast.NotEq: "!=", ast.Gt: ">", ast.GtE: ">=",
               ast.Lt: "<", ast.LtE: "<="}
FOLDS = {"prefix_sum", "high", "low", "suffix", "streak"}

# Optional shortcuts for the confirmation UI. The proof engine never reads them.
EXAMPLES = {
    "prefix_peak": ("最大前缀和（含空前缀）", "high(max(0, prefix_sum(value)))"),
    "ones": ("最长连续1的长度", "high(streak(value == 1))"),
    "positive_gain": ("后项减前项的最大正差，无解返回-1",
                      "high(value - low(value) if value > low(value) else -1)"),
    "absolute_segment": ("连续子数组和的最大绝对值", "high(max(suffix(value), suffix(-value)))"),
}


class Stream:
    def __init__(self, text):
        if type(text) is not str or not 0 < len(text) <= 1024:
            raise ValueError("组合目标需要非空表达式，最多 1024 字符")
        root = ast.parse(text.strip(), mode="eval").body
        if sum(1 for _ in ast.walk(root)) > 160:
            raise ValueError("组合目标过长")
        self.nodes = []
        self.slots = {}
        self.roles = []
        self.index = {}
        end, boolean = self._add(root)
        if boolean:
            raise ValueError("组合目标必须返回整数")
        self._remember(end, root)
        if len(self.slots) > 12:
            raise ValueError("最多 12 个统计量")

    def _remember(self, index, node):
        if index not in self.slots:
            self.slots[index] = len(self.roles)
            self.roles.append(ast.unparse(node))

    def _add(self, node):
        key = ast.dump(node)
        if key in self.index:
            return self.index[key]
        boolean = False
        children = []
        if isinstance(node, ast.Name) and node.id == "value":
            op = "value"
        elif isinstance(node, ast.Constant) and type(node.value) is int:
            op = node.value
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            op, children = "neg", [node.operand]
        elif isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)):
            op = "+" if isinstance(node.op, ast.Add) else "-"
            children = [node.left, node.right]
        elif (isinstance(node, ast.Compare) and len(node.ops) == 1
              and type(node.ops[0]) in COMPARISONS):
            op, boolean = COMPARISONS[type(node.ops[0])], True
            children = [node.left, node.comparators[0]]
        elif isinstance(node, ast.IfExp):
            op, children = "if", [node.test, node.body, node.orelse]
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
              and node.func.id in FOLDS | {"min", "max"} and not node.keywords):
            op, children = node.func.id, node.args
            if len(children) != (1 if op in FOLDS else 2):
                raise ValueError(f"{op} 参数数量错误")
        else:
            raise ValueError("仅支持 value、整数、加减、比较、条件表达式和规定的统计运算")
        args = [self._add(child) for child in children]
        for j, (_, is_bool) in enumerate(args):
            if is_bool != (op in ("streak", "if") and j == 0):
                raise ValueError(f"{op} 的参数类型错误")
        index = len(self.nodes)
        self.nodes.append((op, tuple(i for i, _ in args)))
        self.index[key] = index, boolean
        # Retain point extrema of already stored quantities as observations.
        if op in FOLDS or (op in ("max", "min") and all(
                i in self.slots or type(self.nodes[i][0]) is int for i, _ in args)):
            self._remember(index, node)
        return index, boolean

    def facts(self, refs):
        """Propose local identities. The normal init and step VCs recheck them."""
        facts = []
        for node, slot in self.slots.items():
            op, deps = self.nodes[node]
            args = []
            for j in deps:
                if j in self.slots:
                    args.append(refs[self.slots[j]])
                elif type(self.nodes[j][0]) is int:
                    args.append(z3.IntVal(self.nodes[j][0]))
                else:
                    break
            else:
                v = refs[slot]
                if op in ("max", "min"):
                    a, b = args
                    facts.append(v == z3.If(a > b if op == "max" else a < b, a, b))
                elif op in ("high", "low"):
                    facts.append(v >= args[0] if op == "high" else v <= args[0])
        return facts

    def advance(self, previous, x):
        values = []
        for i, (op, deps) in enumerate(self.nodes):
            args = [values[j] for j in deps]
            if type(op) is int:
                out = z3.IntVal(op)
            elif op == "value":
                out = x
            elif op in POINT:
                out = POINT[op](*args)
            elif op == "if":
                out = z3.If(*args)
            elif op in ("min", "max"):
                a, b = args
                out = z3.If(a < b if op == "min" else a > b, a, b)
            else:
                a, = args
                old = previous[self.slots[i]] if previous is not None else z3.IntVal(0)
                if op == "prefix_sum":
                    out = old + a
                elif op == "streak":
                    out = z3.If(a, old + 1, 0)
                elif op == "suffix":
                    out = z3.If(old + a > 0, old + a, 0)
                elif previous is None:
                    out = a
                else:
                    out = z3.If(a < old if op == "low" else a > old, a, old)
            values.append(out)
        return tuple(values[i] for i in self.slots)

    def expected(self, xs):
        """Independent finite semantics: evaluate whole columns using slices."""
        if not xs:
            raise ValueError("组合目标要求非空列表")
        columns = []
        for op, deps in self.nodes:
            args = [columns[j] for j in deps]
            if type(op) is int:
                column = [op]*len(xs)
            elif op == "value":
                column = xs
            elif op == "if":
                column = [yes if test else no for test, yes, no in zip(*args)]
            elif op in POINT or op in ("min", "max"):
                fn = POINT.get(op, min if op == "min" else max)
                column = [fn(*row) for row in zip(*args)]
            else:
                column = []
                for n in range(1, len(xs)+1):
                    prefix = args[0][:n]
                    if op == "streak":
                        value = next((i for i, hit in enumerate(reversed(prefix)) if not hit), n)
                    elif op == "suffix":
                        value = max(sum(prefix[j:]) for j in range(n+1))
                    else:
                        value = {"prefix_sum": sum, "low": min, "high": max}[op](prefix)
                    column.append(value)
            columns.append(column)
        return columns[-1][-1]
