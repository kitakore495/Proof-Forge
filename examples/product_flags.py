def sign(xs):
    parity = 0
    zero = 0
    for x in xs:
        if x < 0:
            parity = 1 - parity
        if x == 0:
            zero = 1
    return 0 if zero == 1 else 1 - 2 * parity
