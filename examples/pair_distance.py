def separated(events, gap):
    n = len(events)
    for start in range(n):
        for distance in range(1, n - start):
            if events[start] == events[start + distance] and distance >= gap:
                return [start, start + distance]
    return []
