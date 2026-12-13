"""Fixed-step timing helpers shared by the game loop and regression tests."""
import math


def consume_fixed_steps(accumulator, elapsed, step):
    """Return ``(steps, remainder)`` without discarding elapsed simulation time.

    Rendering may run at any rate.  If a device temporarily falls behind, the
    game catches up in fixed-size updates instead of changing movement speed or
    silently throwing game time away.
    """
    step = max(1e-9, float(step))
    total = max(0.0, float(accumulator)) + max(0.0, float(elapsed))
    count = int(math.floor((total + step * 1e-9) / step))
    remainder = max(0.0, total - count * step)
    if remainder >= step:
        count += 1
        remainder -= step
    return count, remainder
