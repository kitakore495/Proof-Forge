def same_offset(readings):
    offsets = {}
    for t, reading in enumerate(readings):
        key = reading - t
        if key in offsets:
            return [offsets[key], t]
        offsets[key] = t
    return []
