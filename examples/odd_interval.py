def countOdds(low, high):
    if low % 2 == 0:
        low += 1
    count = 0
    while low <= high:
        count += 1
        low += 2
    return count
