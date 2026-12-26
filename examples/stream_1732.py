def largestAltitude(gain):
    height = 0
    top = 0
    for x in gain:
        height += x
        top = max(top, height)
    return top
