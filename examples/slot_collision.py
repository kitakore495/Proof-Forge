def collision(ids):
    slots = {}
    for offset, ident in enumerate(ids):
        bucket = ident % 16
        if bucket in slots:
            return [slots[bucket], offset]
        slots[bucket] = offset
    return []
