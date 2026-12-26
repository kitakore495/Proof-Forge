"""Preselected v3.17 diagnostics. Expectations are never sent to the solver."""
from .relations_set import scan


CASES = [
    ("r01", "sum", True, scan("s,c=0,0", "s+=x; c=(c+1)%7", "s+c//7")),
    ("r02", "maximum", True, scan("m=xs[0]; f=0", "m=max(x,m); f=min(6,x); f=max(-2,f)", "m+(f+2)//9")),
    ("r03", "sum", True, scan("s=0; t=0", "s+=x; t=s+x%5", "s+(t-s)//5")),
    ("r04", "gap1", False, scan("a,b=0,0", "a,b=b,max(b,a+x)", "b+(b-a)//1000000")),
    ("r05", "profit", True, scan("m=xs[0]; b=0", "b=max(b,x-m); m=min(m,x); b=max(0,b)", "b")),
    ("r06", "gap1", True, scan("a,b=0,0", "a,b=b//3,max(b,3*(a+x)+x%3)", "b//3")),
    ("r07", "sum", True, scan("a,b=0,0", "a+=(b+x)//7; b=(b+x)%7", "7*a+b+b//7")),
    ("r08", "nonempty", True, scan("t=0; b=xs[0]", "t=max(t+x,x); b=max(t,b); t=min(b,t)", "b")),
    ("r09", "sum", True, scan("s,t=0,0", "s+=x; t=x%2", "s+t-t%2")),
    ("r10", "sum", True, scan("s,t=0,0", "s+=x; t=(x%2)*10", "s+t%10")),
    ("r11", "sum", False, scan("s,c=0,0", "s+=x; c=(c+1)%8", "s+c//7")),
    ("r12", "maximum", False, scan("m=xs[0]; f=0", "m=max(x,m); f=min(7,x); f=max(-2,f)", "m+(f+2)//9")),
    ("r13", "sum", False, scan("s,t=0,0", "s+=x; t=s+x%6", "s+(t-s)//5")),
    ("r14", "gap1", False, scan("a,b=0,0", "a,b=b//3,max(b,3*(a+x)+x%4)", "b//3")),
]
