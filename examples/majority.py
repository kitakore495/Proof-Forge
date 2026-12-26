def majority(xs: list[int]) -> int:
    candidate = 0
    balance = 0
    for x in xs:
        if balance == 0:
            candidate = x
        if x == candidate:
            balance += 1
        else:
            balance -= 1
    hits = 0
    for x in xs:
        if x == candidate:
            hits += 1
    answer = -1
    if 2 * hits > len(xs):
        answer = candidate
    return answer
