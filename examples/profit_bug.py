def profit(prices: list[int]) -> int:
    low = prices[0]
    best = 0
    for price in prices:
        if price - low > best:
            best += price - low
        if price < low:
            low = price
    return best
