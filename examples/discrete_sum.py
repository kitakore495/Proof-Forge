def solve(xs):
    s, t = 0, 0
    for x in xs:
        s += x
        t = (x % 2) * 10
    return s + t % 10
