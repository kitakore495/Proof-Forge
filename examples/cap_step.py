def capped(n, limit):
    total = 0
    while n > 0:
        if total < limit:
            total += 2
        n -= 1
    return total
