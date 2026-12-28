def has_gap(values, delta):
    seen = {}
    for index, value in enumerate(values):
        if delta == 0 or value + delta in seen or value - delta in seen:
            return True
        seen[value] = index
    return False
