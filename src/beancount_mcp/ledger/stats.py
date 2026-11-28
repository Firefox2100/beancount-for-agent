"""The small statistics the forecast and the pattern tools share. Standard library only, deterministic, no hidden state."""

import statistics
from decimal import Decimal
from itertools import combinations

Number = Decimal | float


def median(values: list[Number]) -> Number:
    return statistics.median(values)


def mad(values: list[Number]) -> Number:
    """Median absolute deviation from the median."""
    centre = median(values)
    return median([abs(v - centre) for v in values])


def robust_z(value: float, values: list[float]) -> float | None:
    """How unusual a value is against the others, using the median and MAD so one huge entry does not hide itself.

    0.6745 makes it comparable to a normal z-score. None when the values have no spread to measure against.
    """
    spread = mad(values)
    if spread == 0:
        return None
    return 0.6745 * (value - median(values)) / spread


def ewma(values: list[float], alpha: float = 0.5) -> float:
    """Exponentially weighted moving average: the latest months count most. Starts at the first value."""
    level = values[0]
    for value in values[1:]:
        level = alpha * value + (1 - alpha) * level
    return level


def theil_sen(values: list[float]) -> float:
    """The median of every pairwise slope: a trend per step that a single odd month cannot drag."""
    slopes = [(b - a) / (j - i) for (i, a), (j, b) in combinations(enumerate(values), 2)]
    return median(slopes)


def seasonal_indices(values: list[float]) -> list[float] | None:
    """Twelve multipliers, one per calendar month (index 0 is the first value's month), by ratio to a centred 12-month average.

    Needs 24 months so every month is seen once; None otherwise. The multipliers average to 1.
    """
    n = len(values)
    if n < 24:
        return None
    ratios: dict[int, list[float]] = {m: [] for m in range(12)}
    for t in range(6, n - 6):
        centred = (0.5 * values[t - 6] + sum(values[t - 5:t + 6]) + 0.5 * values[t + 6]) / 12
        if centred > 0:
            ratios[t % 12].append(values[t] / centred)
    if any(not found for found in ratios.values()):
        return None
    raw = [statistics.fmean(ratios[m]) for m in range(12)]
    scale = 12 / sum(raw)
    return [r * scale for r in raw]


def quantile(sorted_values: list[float], q: float) -> float:
    """Linear interpolation between ranks, on values already sorted."""
    if len(sorted_values) == 1:
        return sorted_values[0]
    position = q * (len(sorted_values) - 1)
    low = int(position)
    high = min(low + 1, len(sorted_values) - 1)
    return sorted_values[low] + (sorted_values[high] - sorted_values[low]) * (position - low)
