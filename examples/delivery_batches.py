def batches(n):
    delivered = 0
    while n >= 6:
        delivered += 4
        n -= 4
    return delivered
