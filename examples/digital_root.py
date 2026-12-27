def digital_root(n):
    while n >= 10:
        n -= 9
    return n
