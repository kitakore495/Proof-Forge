"""Exploratory, intentionally harder diagnostics authored after the first set."""
from .relations_set import scan


CASES = [
    ("x01", "sum", True, scan("s,t=0,0", "s+=x; t=x%3", "s+t//3")),
    ("x02", "sum", True, scan("a,b=0,0", "a=2*(a//2+x)+x%2; b=3*(b//3-x)+x%3", "2*(a//2)+b//3")),
    ("x03", "gap1", True, scan("a,b=0,0", "a,b=b//2,max(b,2*(a+x)+x%2)", "b//2")),
    ("x04", "maximum", True, scan("m=xs[0]; t=0", "m=max(x,m); t=x%4", "m+t//4")),
    ("x05", "segment", True, scan("s,lo,b=0,0,0", "s+=x; lo=min(s,lo); b=max(b,s-lo)", "b")),
    ("x06", "gap1", True, scan("take,skip,b=0,0,0", "take,skip=skip+x,b; b=max(take,skip)", "b")),
    ("x07", "gap1", False, scan("a,b=0,0", "a,b=b//2,max(b,2*(a+x)+x%3)", "b//2")),
    ("x08", "maximum", False, scan("m=xs[0]; t=0", "m=max(x,m); t=x%5", "m+t//4")),
]
