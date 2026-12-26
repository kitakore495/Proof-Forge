def rotate(n):
    p = 2
    while n > 0:
        p = (p + 2) % 5
        n -= 1
    return p
