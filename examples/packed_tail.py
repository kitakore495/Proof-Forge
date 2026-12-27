def solve(xs):
    b=xs[0]; t=10
    for x in xs:
        b=max(b,(t+3*x-10)//3); t=max(10,10+3*((t+3*x-10)//3)+x%3)
    return b
