"""Authored diagnostic cases frozen before implementing relation search.
The negative-reward example from v3.15 is deliberately excluded.
"""


def scan(start, update, result):
    return f"def solve(xs):\n    {start}\n    for x in xs:\n        {update}\n    return {result}\n"


CASES = [
    ("s01", "sum", True, scan("s=0", "s+=x", "s")),
    ("s02", "sum", True, scan("s=13", "s+=x", "s-13")),
    ("s03", "sum", True, scan("p,q=0,0", "p,q=p+2*x,q-x", "p+q")),
    ("s04", "maximum", True, scan("h=xs[0]; m=7-3*h", "m=min(m,7-3*x)", "(7-m)//3")),
    ("s05", "gap1", True, scan("p,q=5,5", "p,q=q,max(q,p+2*x)", "(q-5)//2")),
    ("s06", "profit", True, scan("m=xs[0]; b=4", "b=max(b,x-m+4); m=min(x,m)", "b-4")),
    ("s07", "nonempty", True, scan("t=0; b=xs[0]", "t=max(x,t+x); b=max(b,t)", "b")),
    ("s08", "segment", True, scan("t,b=3,3", "t=max(3,t+x); b=max(b,t)", "b-3")),
    ("s09", "sum", True, scan("a,b=0,0", "a,b=a+(b+x)//5,(b+x)%5", "5*a+b")),
    ("s10", "sum", True, scan("a=0", "a=2*(a//2+x)+x%2", "a//2")),
    ("s11", "maximum", True, scan("h=xs[0]; m=2*h", "m=max(m,2*x+x%2)", "m//2")),
    ("s12", "gap1", True, scan("a,b=0,0", "a,b=b,max(b,2*(a//2+x)+x%2)", "b//2")),
    ("s13", "sum", False, scan("s=13", "s+=x", "s-12")),
    ("s14", "profit", False, scan("m=xs[0]; b=4", "b=max(b,x-m+4); m=max(x,m)", "b-4")),
    ("s15", "gap1", False, scan("p,q=5,5", "p,q=q,max(q,q+2*x)", "(q-5)//2")),
    ("s16", "sum", False, scan("a=0", "a=2*(a//2+x)+x%3", "a//2")),
]
