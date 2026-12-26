def max_subarray(nums):
    tail = 0
    best = nums[0]
    for x in nums:
        if tail < 0:
            tail = 0
        tail += x
        if tail > best:
            best = tail
    return best
