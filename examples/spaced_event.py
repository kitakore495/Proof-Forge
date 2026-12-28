def separated(events, gap):
    first = {}
    for tick, code in enumerate(events):
        if code in first and tick - first[code] >= gap:
            return [first[code], tick]
        if code not in first:
            first[code] = tick
    return []
