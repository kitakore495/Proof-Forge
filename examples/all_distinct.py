def distinct(xs):
    known = {}
    for pos, x in enumerate(xs):
        if x in known:
            return False
        known[x] = pos
    return True
