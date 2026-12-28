def repeated(events: list[int], window: int) -> bool:
    last = {}
    for tick, code in enumerate(events):
        if code in last and tick - last[code] <= window:
            return True
        last[code] = tick
    return False
