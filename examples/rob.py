def rob(houses):
    previous = 0
    best = 0
    for value in houses:
        updated = max(best, previous + value)
        previous = best
        best = updated
    return best
