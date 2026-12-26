def waysToSplitArray(nums: list[int]) -> int:
    right = sum(nums)
    n = len(nums)
    left = 0
    answer = 0
    for i, x in enumerate(nums):
        left += x
        right -= x
        if i < n - 1 and left >= right:
            answer += 1
    return answer
