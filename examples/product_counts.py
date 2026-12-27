def sign(nums):
    z = 0
    neg = 0
    for x in nums:
        if x == 0:
            z += 1
        elif x < 0:
            neg += 1
    if z != 0:
        return 0
    return -1 if neg % 2 == 1 else 1
