def operations(nums):
    cost = 0
    for x in nums:
        if x % 3 != 0:
            cost += 1
    return cost
