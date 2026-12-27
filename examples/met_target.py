def numberOfEmployeesWhoMetTarget(hours: list[int], target: int) -> int:
    total = 0
    for i, h in enumerate(hours):
        if h >= target:
            total += 1
    return total
