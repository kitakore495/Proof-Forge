"""Self-authored challenge set, including changes of representation.
Only source and goal enter the proposer. Last pair is the mutation.
"""
from experiments.relations_set import scan


CASES = [
    ("price", "profit", scan("best=0; first=xs[0]; low0=3*first+first%3",
        "low0=min(low0,3*x+x%3); best=max(best,(3*x-low0+2)//3)", "best"),
        ("+2)//3", "+1)//3")),
    ("spaced", "gap1", scan("a,b=0,0",
        "a,b=4*b+x%4,max(b,(a+4*x)//4)", "b"),
        ("x%4", "x%5")),
    ("suffix", "nonempty", scan("best=xs[0]; t=0",
        "best=max(best,(t+3*x)//3); t=max(0,3*((t+3*x)//3)+x%3)", "best"),
        ("best=xs[0]", "best=0")),
    ("sum_tag", "sum", scan("s,tag=0,0",
        "s+=x; tag+=6*(x%5)", "s+(tag+2)%3-2"),
        ("6*(x%5)", "5*(x%5)")),
    ("parity", "maximum", """def solve(xs):
    start = xs[0]
    a = start + 7
    b = start + 7
    best = start + 7
    for x in xs:
        if x % 2 == 0:
            a = max(a, x + 7)
        else:
            b = max(b, x + 7)
        best = max(a, b)
    return best - 7
""", ("best = max", "best = min")),
    ("shift_tail", "nonempty", scan("b=xs[0]; t=8",
        "b=max(b,t+x-8); t=max(8,t+x)", "b"),
        ("t=8", "t=9")),
    ("partition", "profit", """def solve(xs):
    low = xs[0]
    a,b,best = 2,2,2
    for x in xs:
        low = min(low, x)
        if x < 0:
            a = max(a, x - low + 2)
        else:
            b = max(b, x - low + 2)
        best = max(a, b)
    return best - 2
""", ("return best - 2", "return best - 1")),
    ("lagged", "gap2", scan("p,q,r=0,0,0",
        "p,q,r=5*q+x%5,r,max(r,(p+5*x)//5)", "r"),
        ("5*q", "5*r")),
    ("two_min", "profit", """def solve(xs):
    a = xs[0]
    b = xs[0]
    low = xs[0]
    best = 0
    for x in xs:
        if x < 0:
            a = min(a, x)
        else:
            b = min(b, x)
        low = min(a, b)
        best = max(best, x-low)
    return best
""", ("low = min", "low = max")),
    ("shift_choice", "gap1", scan("take,skip,b=9,9,9",
        "take,skip=skip+x,b; b=max(take,skip)", "b-9"),
        ("skip+x", "take+x")),
    ("tag_pair", "sum", scan("s,p,q=0,0,0",
        "s+=x; p+=x%4; q+=x%4+5*(x%3)", "s+(q+1-p)%5-1"),
        ("5*(x%3)", "4*(x%3)")),
    ("tail_delta", "segment", scan("s,m,b=0,0,0",
        "s+=x; m=min(m,s); b=max(b,s-m)", "b"),
        ("min(m,s)", "max(m,s)")),
    ("weighted", "sum", scan("s,p,q=0,0,0",
        "s+=x; p+=x%5; q+=2*(x%5)+7*(x%3)", "s+(q+3-2*p)%7-3"),
        ("7*(x%3)", "6*(x%3)")),
    ("packed", "nonempty", scan("b=xs[0]; t=10",
        "b=max(b,(t+3*x-10)//3); t=max(10,10+3*((t+3*x-10)//3)+x%3)", "b"),
        ("t=10", "t=13")),
    ("scaled_peak", "maximum", """def solve(xs):
    h = xs[0]
    a = 3*h+5
    b = 3*h+5
    peak = 3*h+5
    for x in xs:
        if x < 0:
            a = max(a, 3*x+5+x%3)
        else:
            b = max(b, 3*x+5+x%3)
        peak = max(a, b)
    return (peak-5)//3
""", ("return (peak-5)", "return (peak-2)")),
    ("split_sum", "sum", scan("a,b=0,0",
        "a+=2*x; b+=x%7", "a//2"),
        ("2*x", "3*x")),
    ("clip", "nonempty", scan("t=0; b=xs[0]",
        "b=max(b,t+x); t=max(0,t+x)", "b"),
        ("b=xs[0]", "b=0")),
]
