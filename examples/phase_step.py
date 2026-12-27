def phase(n):
    code = 2
    while n > 0:
        code = (code + 3) % 8
        n -= 1
    return code
