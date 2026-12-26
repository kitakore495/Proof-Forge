def drain(n):
    enabled = 1
    while n > 0:
        if enabled > 0:
            n -= 1
    return n
