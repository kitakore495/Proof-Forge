def findMaxConsecutiveOnes(nums):
    run = 0
    best = 0
    for x in nums:
        if x == 1:
            run += 1
        else:
            run = 0
        best = max(best, run)
    return best
