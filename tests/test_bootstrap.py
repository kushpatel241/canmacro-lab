import numpy as np
import pytest

from canmacro.validation import bootstrap


def _autoregressive(phi: float, n: int, seed: int) -> bootstrap.Floats:
    noise = np.random.default_rng(seed).normal(size=n)
    series = np.empty(n)
    series[0] = noise[0]
    for t in range(1, n):
        series[t] = phi * series[t - 1] + noise[t]
    return series


def test_same_seed_gives_identical_output() -> None:
    first, second = (
        bootstrap.stationary_indices(120, 4.0, 200, np.random.default_rng(42)) for _ in range(2)
    )
    assert np.array_equal(first, second)
    other = bootstrap.stationary_indices(120, 4.0, 200, np.random.default_rng(43))
    assert not np.array_equal(first, other)


def test_blocks_are_consecutive_and_have_the_requested_average_length() -> None:
    rows = bootstrap.stationary_indices(500, 5.0, 400, np.random.default_rng(1))
    assert rows.min() >= 0
    assert rows.max() < 500
    continues = (np.diff(rows, axis=1) % 500) == 1
    # A new block starts with probability 1/5, and lands on the next row 1 time in 500.
    assert continues.mean() == pytest.approx(0.8 + 0.2 / 500, abs=0.005)


@pytest.mark.parametrize("phi", [0.3, 0.6, 0.8])
def test_block_length_matches_the_exact_answer_for_an_autoregression(phi: float) -> None:
    n = 5000
    exact = (2 * phi / (1 - phi**2)) ** (2 / 3) * n ** (1 / 3)
    found = np.median(
        [bootstrap.optimal_block_length(_autoregressive(phi, n, s)) for s in range(15)]
    )
    assert found == pytest.approx(exact, rel=0.2)


def test_block_length_is_short_without_dependence_and_capped() -> None:
    independent = np.random.default_rng(3).normal(size=2000)
    assert bootstrap.optimal_block_length(independent) < 5
    assert bootstrap.optimal_block_length(np.arange(250.0)) <= np.ceil(3 * np.sqrt(250))
    assert bootstrap.optimal_block_length(np.zeros(50)) == 1


def _mean_interval(series: bootstrap.Floats, block: float) -> bootstrap.Interval:
    n = len(series)
    weights = bootstrap.resample_counts(n, block, 4000, np.random.default_rng(42))
    found = bootstrap.interval(weights @ series / n, n)
    assert found is not None
    return found


def test_interval_matches_theory_for_independent_data() -> None:
    series = np.random.default_rng(5).normal(0.5, 1, 400)
    found = _mean_interval(series, 1)
    error = series.std(ddof=1) / 20
    assert found.standard_error == pytest.approx(error, rel=0.05)
    assert found.low == pytest.approx(series.mean() - 1.966 * error, abs=0.02)
    assert found.high == pytest.approx(series.mean() + 1.966 * error, abs=0.02)


def test_blocks_widen_the_interval_when_data_are_persistent() -> None:
    series = _autoregressive(0.7, 1500, 9)
    exact = 1 / (1 - 0.7) / np.sqrt(1500)
    assert _mean_interval(series, 1).standard_error < 0.6 * exact
    block = bootstrap.optimal_block_length(series)
    assert _mean_interval(series, block).standard_error == pytest.approx(exact, rel=0.25)


def test_too_few_observations_give_no_interval() -> None:
    draws = np.random.default_rng(1).normal(size=1000)
    assert bootstrap.interval(draws, 4) is None
    small, large = bootstrap.interval(draws, 5), bootstrap.interval(draws, 500)
    assert small is not None
    assert large is not None
    assert small.high - small.low > large.high - large.low


def test_weighted_median_equals_the_median_of_the_repeated_values() -> None:
    values = np.array([3.0, -1.0, 7.0, 2.0])
    weights = np.array([[1, 1, 1, 1], [0, 3, 1, 0], [2, 0, 0, 1], [0, 0, 0, 0]], dtype=float)
    found = bootstrap.weighted_median(values, weights)
    expected = [np.median(np.repeat(values, w.astype(int))) for w in weights[:3]]
    assert found[:3].tolist() == expected
    assert np.isnan(found[3])


def test_impossible_requests_are_refused() -> None:
    with pytest.raises(ValueError, match="block length"):
        bootstrap.stationary_indices(10, 0.5, 5, np.random.default_rng(1))
