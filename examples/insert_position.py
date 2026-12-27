def searchInsert(nums: list[int], target: int) -> int:
    left = 0
    right = len(nums) - 1
    while left <= right:
        p = left + (right - left) // 2
        if target > nums[p]:
            left = p + 1
        else:
            right = p - 1
    return left
