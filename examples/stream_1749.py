def maxAbsoluteSum(nums):
    up = 0
    down = 0
    best = 0
    for x in nums:
        up = max(0, up + x)
        down = min(0, down + x)
        best = max(best, up)
        best = max(best, -down)
    return best
