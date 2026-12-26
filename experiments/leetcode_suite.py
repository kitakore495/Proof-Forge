"""v3.21 sample. Original standalone solutions, no copied submissions."""
from dataclasses import dataclass, replace
from pathlib import Path

EX = Path(__file__).resolve().parents[1] / "examples"
URLS = {
    "1": "https://leetcode.cn/problems/two-sum/",
    "11": "https://leetcode.com/problems/container-with-most-water/description/",
    "53": "https://leetcode.com/problems/maximum-subarray/description/",
    "69": "https://leetcode.com/problems/sqrtx/description/",
    "121": "https://leetcode.com/problems/best-time-to-buy-and-sell-stock/description/",
    "198": "https://leetcode.com/problems/house-robber/description/",
    "238": "https://leetcode.com/problems/product-of-array-except-self/description/",
    "485": "https://leetcode.com/problems/max-consecutive-ones/description/",
    "560": "https://leetcode.com/problems/subarray-sum-equals-k/description/",
    "704": "https://leetcode.com/problems/binary-search/description/",
    "724": "https://leetcode.com/problems/find-pivot-index/description/",
    "1523": "https://leetcode.com/problems/count-odd-numbers-in-an-interval-range/description/",
    "1688": "https://leetcode.com/problems/count-of-matches-in-tournament/description/",
    "1732": "https://leetcode.com/problems/find-the-highest-altitude/description/",
    "1749": "https://leetcode.com/problems/maximum-absolute-sum-of-any-subarray/description/",
    "1991": "https://leetcode.com/problems/find-the-middle-index-in-array/description/",
    "2016": "https://leetcode.com/problems/maximum-difference-between-increasing-elements/description/",
    "2270": "https://leetcode.com/problems/number-of-ways-to-split-array/description/",
    "2651": "https://leetcode.com/problems/calculate-delayed-arrival-time/description/",
    "2739": "https://leetcode.com/problems/total-distance-traveled/description/",
    "17.10": "https://leetcode.cn/problems/find-majority-element-lcci/"
}


@dataclass(frozen=True)
class Task:
    number: str
    group: str
    family: str
    source: str
    spec: str | None
    gap: str = ""
    parser: str = "scan"
    variant: str = "primary"

    @property
    def key(self):
        return self.number + "/" + self.variant


def tasks():
    for number, family, name in [
        ("53", "segment_dp", "kadane"), ("121", "extrema", "profit"),
        ("198", "gap_dp", "rob"), ("724", "first", "pivot"),
        ("2270", "count", "split_count"), ("17.10", "vote", "majority"),
        ("1688", "integer_loop", "tournament"),
    ]:
        spec = name + ("_contract" if name == "tournament" else "")
        yield Task(number, "history", family, (EX / (name+".py")).read_text(encoding="utf8"),
                   (EX / (spec+".toml")).read_text(encoding="utf8"))

    yield Task("1991", "near", "first", """def findMiddleIndex(nums):
    right = sum(nums)
    left = 0
    for i, x in enumerate(nums):
        right -= x
        if right == left:
            return i
        left += x
    return -1
""", '[first_match]\nwhen = "left == right"')

    yield Task("1523", "extra", "stride", """def countOdds(low, high):
    if low % 2 == 0:
        low += 1
    count = 0
    while low <= high:
        count += 1
        low += 2
    return count
""", """[contract]
requires = "old_low >= 0 and old_high >= old_low"
ensures = "result == (old_high + 1) // 2 - old_low // 2"
""")
    yield Task("2739", "extra", "resource", """def distanceTraveled(main, spare):
    distance = 0
    while main >= 5 and spare > 0:
        main -= 4
        spare -= 1
        distance += 50
    return distance + 10 * main
""", """[contract]
requires = "old_main >= 1 and old_spare >= 1"
ensures = "(old_spare <= (old_main - 1) // 4 and result == 10 * (old_main + old_spare)) or (old_spare > (old_main - 1) // 4 and result == 10 * (old_main + (old_main - 1) // 4))"
""")
    yield Task("2651", "extra", "modulo", """def findDelayedArrivalTime(arrival, delay):
    time = arrival + delay
    if time >= 24:
        time -= 24
    return time
""", """[contract]
requires = "old_arrival >= 1 and old_arrival <= 23 and old_delay >= 1 and old_delay <= 24"
ensures = "result == (old_arrival + old_delay) % 24"
""")
    yield Task("1732", "extra", "prefix_max", """def largestAltitude(gain):
    height = 0
    top = 0
    for x in gain:
        height += x
        top = max(top, height)
    return top
""", None, "含空前缀的最大前缀和")
    yield Task("485", "extra", "run", """def findMaxConsecutiveOnes(nums):
    run = 0
    best = 0
    for x in nums:
        if x == 1:
            run += 1
        else:
            run = 0
        best = max(best, run)
    return best
""", None, "最长连续真值段")
    yield Task("2016", "extra", "extrema", """def maximumDifference(nums):
    least = nums[0]
    best = -1
    for x in nums:
        if x > least:
            best = max(best, x - least)
        least = min(least, x)
    return best
""", None, "严格正差的最大值，无解返回 -1 而非 profit 的 0", "nonempty")
    yield Task("1749", "extra", "segment_dp", """def maxAbsoluteSum(nums):
    up = 0
    down = 0
    best = 0
    for x in nums:
        up = max(0, up + x)
        down = min(0, down + x)
        best = max(best, up)
        best = max(best, -down)
    return best
""", None, "最大连续段绝对和，需组合最大与最小方向")
    yield Task("69", "extra", "binary", """def mySqrt(x):
    lo = 0
    hi = x + 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if mid * mid <= x:
            lo = mid
        else:
            hi = mid
    return lo
""", None, "平方上下界需要非常量乘法", "integer")
    yield Task("704", "extra", "binary", """def search(nums, target):
    lo = 0
    hi = len(nums)
    while lo < hi:
        mid = (lo + hi) // 2
        if nums[mid] < target:
            lo = mid + 1
        else:
            hi = mid
    if lo < len(nums) and nums[lo] == target:
        return lo
    return -1
""", None, "有序列表与外部目标的查找规约")
    yield Task("11", "extra", "two_pointer", """def maxArea(height):
    i = 0
    j = len(height) - 1
    best = 0
    while i < j:
        best = max(best, (j - i) * min(height[i], height[j]))
        if height[i] < height[j]:
            i += 1
        else:
            j -= 1
    return best
""", None, "双下标对面积取最大值")
    yield Task("560", "extra", "hash_prefix", """def subarraySum(nums, k):
    seen = {0: 1}
    total = 0
    answer = 0
    for x in nums:
        total += x
        answer += seen.get(total - k, 0)
        seen[total] = seen.get(total, 0) + 1
    return answer
""", None, "任意子段之和等于外部参数的配对计数")
    yield Task("1", "extra", "hash_lookup", """def twoSum(nums, target):
    seen = {}
    for i, x in enumerate(nums):
        if target - x in seen:
            return [seen[target - x], i]
        seen[x] = i
    return []
""", None, "返回不同下标的二元组与唯一解前提")
    yield Task("238", "extra", "products", """def productExceptSelf(nums):
    result = []
    product = 1
    for x in nums:
        result.append(product)
        product *= x
    product = 1
    for i in range(len(nums) - 1, -1, -1):
        result[i] *= product
        product *= nums[i]
    return result
""", None, "列表输出与去除本项后的乘积")


def controls():
    base = {t.number: t for t in tasks()}
    for number, label, src in [
        ("724", "indexed", """def pivotIndex(nums):
    total = sum(nums)
    left = 0
    for i in range(len(nums)):
        if left == total - left - nums[i]:
            return i
        left += nums[i]
    return -1
"""),
        ("198", "parallel", """def rob(nums):
    a = 0
    b = 0
    for x in nums:
        a, b = b, max(b, a + x)
    return b
"""),
        ("1523", "closed", """def countOdds(low, high):
    return (high - low) // 2 + (low % 2 + high % 2 + 1) // 2
"""),
        ("2739", "expanded", """def distanceTraveled(main, spare):
    distance = 0
    while main >= 5:
        main -= 5
        distance += 50
        if spare > 0:
            spare -= 1
            main += 1
    return distance + 10 * main
"""),
    ]:
        yield replace(base[number], variant=label, source=src)
    for number, old, new in [
        ("724", "return i", "return i + 1"),
        ("2270", "left >= right", "left > right"),
        ("1688", "return total", "return total + 1"),
        ("1523", "low <= high", "low < high"),
        ("2739", "main -= 4", "main -= 5"),
        ("2651", "time >= 24", "time > 24"),
    ]:
        t = base[number]
        assert old in t.source
        yield replace(t, variant="bug", source=t.source.replace(old, new))
