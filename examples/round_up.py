def round_up(x, offset):
    y = x + offset
    if y % 3 == 0:
        batches = y // 3
    else:
        batches = y // 3 + 1
    return batches
