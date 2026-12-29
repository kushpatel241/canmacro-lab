import numpy as np
import pandas as pd
import pytest

from canmacro.features import pooled

REGIMES = ["a", "b", "c", "d"]


def _panel(
    pattern: np.ndarray | None = None, months: int = 240, seed: int = 4
) -> tuple[pd.DataFrame, pd.Series]:
    rng = np.random.default_rng(seed)
    index = pd.period_range("2000-01", periods=months, freq="M")
    which = rng.permutation(np.arange(months) % 4)
    shared = rng.normal(0, 1, (months, 1))
    noise = shared * [1.0, -1.0, 0.5] + rng.normal(0, 2, (months, 3))
    if pattern is not None:
        noise = noise + pattern[which]
    regime = pd.Series(np.array(REGIMES)[which], index=index)
    return pd.DataFrame(noise, index=index, columns=["X", "Y", "Z"]), regime


def test_pooled_effects_match_a_direct_calculation() -> None:
    excess, regime = _panel()
    found = pooled.estimate(excess, regime, 1)
    months, sectors = excess.shape
    centred = excess - excess.mean()
    count = regime.value_counts()
    for effect in found.effects:
        inside = regime == effect.regime
        assert effect.months == count[effect.regime]
        assert effect.value == pytest.approx(excess[inside].to_numpy().mean())
        # With every sector present every month, clustering by month reduces to this formula.
        monthly = excess[inside].mean(axis=1)
        rows, parameters = months * sectors, 4 + sectors - 1
        scale = months / (months - 1) * (rows - 1) / (rows - parameters)
        spread = ((monthly - monthly.mean()) ** 2).sum() / count[effect.regime] ** 2
        assert effect.error_month == pytest.approx(np.sqrt(spread * scale))
    assert centred.mean().abs().max() < 1e-12


def test_month_clustering_decides_and_sector_clustering_is_only_reported() -> None:
    undefined = 0
    for seed in range(8):
        excess, regime = _panel(seed=seed)
        for effect in pooled.estimate(excess, regime, 1).effects:
            assert effect.high - effect.value == pytest.approx(
                1.9699 * effect.error_month, rel=1e-3
            )
            assert effect.detectable == pytest.approx(2.812 * effect.error_month, rel=1e-3)
            assert effect.sector_clusters == 3
            if np.isnan(effect.error_both):
                undefined += 1
                assert np.isnan(effect.low_both)
            else:
                reach = effect.high_both - effect.value
                assert reach == pytest.approx(4.3027 * effect.error_both, rel=1e-3)
    assert undefined < 32


def test_opposite_responses_cancel_in_the_pooled_model_but_not_in_the_joint_test() -> None:
    """The reason the joint test exists."""
    pattern = np.zeros((4, 3))
    pattern[0], pattern[1] = [2.0, -2.0, 0.0], [-2.0, 2.0, 0.0]
    without, found = pooled.estimate(*_panel(), 1), pooled.estimate(*_panel(pattern), 1)
    # Large opposite effects leave the pooled model exactly as it was.
    assert found.same_for_all.statistic == pytest.approx(without.same_for_all.statistic)
    assert [e.value for e in found.effects] == pytest.approx([e.value for e in without.effects])
    assert without.any_sector.p_value > 0.001
    assert found.any_sector.p_value < 1e-6
    assert found.any_sector.verdict == "rejected at 5%"


def test_a_shared_response_is_found() -> None:
    pattern = np.zeros((4, 3))
    pattern[2] = 1.5
    found = pooled.estimate(*_panel(pattern), 1)
    assert found.same_for_all.p_value < 0.001


def test_fixed_differences_between_sectors_are_not_mistaken_for_regime_effects() -> None:
    excess, regime = _panel()
    plain = pooled.estimate(excess, regime, 1).any_sector
    shifted = pooled.estimate(excess.add([5.0, 0.0, -5.0], axis=1), regime, 1).any_sector
    assert shifted.statistic == pytest.approx(plain.statistic)
    assert shifted.restrictions == 9


def test_detectable_size_falls_with_more_data_and_repeats_exactly() -> None:
    short = pooled.estimate(*_panel(months=120), 1).any_sector
    long = pooled.estimate(*_panel(months=480), 1).any_sector
    assert long.detectable == pytest.approx(short.detectable / 2, rel=0.2)
    assert pooled.estimate(*_panel(months=120), 1).any_sector == short


def test_incomplete_panels_are_refused() -> None:
    excess, regime = _panel()
    broken = excess.copy()
    broken.iloc[3, 0] = np.nan
    with pytest.raises(ValueError, match="complete"):
        pooled.estimate(broken, regime, 1)
    with pytest.raises(ValueError, match="complete"):
        pooled.estimate(excess, regime.iloc[1:], 1)
