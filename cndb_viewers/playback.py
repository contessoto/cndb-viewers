def next_frame(current, first, last, reverse, mode):
    if first > last:
        raise ValueError("From must be at or before To.")
    start = last if reverse else first
    if current < first or current > last:
        return start, reverse
    if first == last:
        return None, reverse
    step = -1 if reverse else 1
    target = current + step
    if first <= target <= last:
        return target, reverse
    if mode == "Loop":
        return start, reverse
    if mode == "Ping-pong":
        return current - step, not reverse
    return None, reverse
