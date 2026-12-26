def batches(n):
    count = 0
    while n > 0:
        if n >= 3:
            n -= 3
        else:
            n = 0
        count += 1
    return count
