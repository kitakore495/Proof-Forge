def peak_count(values):
    peak = values[0]
    for x in values:
        peak = max(peak, x)
    n = 0
    misses = 0
    for value in values:
        n += 1
        if value != peak:
            misses += 1
    return n - misses
