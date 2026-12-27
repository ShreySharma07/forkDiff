import pytest

from forkdiff.stats import fisher_drop, max_hidden_rate


@pytest.mark.parametrize("runs, rate", [(0, 1.0), (5, 0.451), (10, 0.259), (20, 0.139)])
def test_max_hidden_rate(runs, rate):
    assert max_hidden_rate(runs) == pytest.approx(rate, abs=0.001)


@pytest.mark.parametrize(
    "counts, p",
    [
        ((5, 5, 0, 3), 1 / 56),
        ((5, 5, 1, 3), 3 / 28),
        ((3, 3, 0, 1), 1 / 4),
        ((10, 10, 3, 3), 1.0),
        ((0, 5, 0, 3), 1.0),
        # Fisher's tea-tasting table, whose one-sided p-value is 17/70.
        ((3, 4, 1, 4), 17 / 70),
    ],
)
def test_fisher_drop(counts, p):
    assert fisher_drop(*counts) == pytest.approx(p)
