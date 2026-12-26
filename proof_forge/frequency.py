"""Declarative frequency goals and independent concrete oracles."""
from collections import Counter
from dataclasses import dataclass
import tomllib

import z3


@dataclass(frozen=True)
class Goal:
    selector: str
    p: int = 1
    q: int = 2

    def __post_init__(self):
        if self.selector not in ("threshold", "max", "min", "first", "last"):
            raise ValueError("未知的选择规则")
        if (type(self.p) is not int or type(self.q) is not int
                or not (1 <= self.p < self.q <= 10000 and 2*self.p >= self.q)):
            raise ValueError("门槛须为至少一半且小于一的整数分数，分母不超过 10000")
        if not self.allows_empty and (self.p, self.q) != (1, 2):
            raise ValueError("位置或极值计数不接受门槛")

    @property
    def allows_empty(self):
        return self.selector == "threshold"

    @property
    def description(self):
        if self.allows_empty:
            return (f"整数列表，返回出现次数严格超过总数 {self.p}/{self.q} 的元素，"
                    "不存在或输入为空时返回 -1")
        label = {"max": "最大值", "min": "最小值", "first": "首项", "last": "末项"}
        return f"非空整数列表，返回{label[self.selector]}在整个列表中的出现次数"

    def expected(self, xs):
        counts = Counter(xs)
        if self.allows_empty:
            return next((v for v, n in counts.items() if self.q*n > self.p*len(xs)), -1)
        if not xs:
            raise ValueError("该计数目标要求非空列表")
        key = {"max": max, "min": min, "first": lambda a: a[0], "last": lambda a: a[-1]}
        return counts[key[self.selector](xs)]

    def fold(self, old, x):
        if self.selector == "max":
            return z3.If(x > old, x, old)
        if self.selector == "min":
            return z3.If(x < old, x, old)
        if self.selector == "last":
            return x
        if self.selector == "first":
            return old
        raise ValueError("频率门槛没有指定的候选递推")

    def output(self, key, count, size):
        if self.allows_empty:
            return z3.If(self.q * count > self.p * size, key, -1)
        return count

    def symbolic(self, xs):
        def count(key):
            return z3.Sum([z3.If(x == key, 1, 0) for x in xs])
        if self.allows_empty:
            result = z3.IntVal(-1)
            for key in xs:
                result = z3.If(self.q * count(key) > self.p * len(xs), key, result)
            return result
        key = xs[0]
        for x in xs[1:]:
            key = self.fold(key, x)
        return count(key)

    def spec(self):
        fields = f'p = {self.p}\nq = {self.q}\n' if self.allows_empty else ""
        return f'[frequency]\nselector = "{self.selector}"\n' + fields


def read_goal(spec):
    data = tomllib.loads(spec)
    obj = data.get("frequency")
    if set(data) != {"frequency"} or not isinstance(obj, dict):
        raise ValueError("两轮统计需要单独的 [frequency]")
    fields = {"selector", "p", "q"} if obj.get("selector") == "threshold" else {"selector"}
    if set(obj) != fields:
        raise ValueError("门槛需要 selector、p、q，其余统计仅需 selector")
    return Goal(**obj)


PRESETS = {
    "主元素": Goal("threshold"),
    "严格超过三分之二": Goal("threshold", 2, 3),
    "最大值出现次数": Goal("max"),
    "最小值出现次数": Goal("min"),
    "首项出现次数": Goal("first"),
    "末项出现次数": Goal("last"),
}
