"""Small exact statistics, so no numerical dependency is needed."""

from math import comb


def max_hidden_rate(clean_runs: int, confidence: float = 0.95) -> float:
    """Highest failure rate still consistent with seeing no failure in `clean_runs`."""
    if clean_runs <= 0:
        return 1.0
    return 1 - (1 - confidence) ** (1 / clean_runs)


def fisher_drop(base_pass: int, base_n: int, other_pass: int, other_n: int) -> float:
    """One-sided Fisher exact p-value that `other` passes less often than `base`."""
    total = base_n + other_n
    passes = base_pass + other_pass
    lowest = max(0, passes - base_n)
    ways = sum(
        comb(other_n, k) * comb(base_n, passes - k) for k in range(lowest, other_pass + 1)
    )
    return ways / comb(total, passes)
