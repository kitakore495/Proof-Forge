def maxSubArray(nums):
    best = nums[0]
    tail = 0
    for x in nums:
        best = max(best, tail + x)
        tail = max(0, tail + x)
    return best
