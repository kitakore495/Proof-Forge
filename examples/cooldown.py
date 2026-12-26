def schedule(rewards):
    older = 0
    previous = 0
    best = 0
    for reward in rewards:
        take = older + reward
        older = previous
        previous = best
        if take > best:
            best = take
    return best
