def maximumDifference(nums):
    least = nums[0]
    best = -1
    for x in nums:
        if x > least:
            best = max(best, x - least)
        least = min(least, x)
    return best
