def underflow(changes: list[int], initial: int) -> bool:
    level = initial
    for change in changes:
        level += change
        if level < 0:
            return True
    return False
