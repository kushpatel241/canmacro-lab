from pathlib import Path

import pytest
from pydantic import ValidationError

from canmacro import config
from canmacro.config import Config, EventRule, MissingSecretError, SeriesSpec


@pytest.fixture(scope="module")
def cfg() -> Config:
    return config.load_config()


def test_brief_defaults(cfg: Config) -> None:
    series = cfg.series.series
    assert series["cpi"].publication_lag_days == 30
    assert series["unemployment_rate"].publication_lag_days == 15
    assert series["usdcad"].publication_lag_days == 0
    assert series["wti"].publication_lag_days == 8  # weekly EIA release
    assert cfg.costs.transaction_cost_bps == 10
    assert cfg.costs.borrow_cost_annual == 0.01
    assert cfg.costs.max_gross_exposure == 1
    assert cfg.costs.random_seed == 42
    assert cfg.regimes.min_dwell_months == 1
    assert len(cfg.events.events) == 10
    assert len({e.id for e in cfg.events.events}) == 10


def test_core_sectors_have_mechanisms(cfg: Config) -> None:
    core = {s.ticker: s for s in cfg.sectors.sectors.values() if not s.optional}
    assert set(core) == {"XFN.TO", "XEG.TO", "XMA.TO", "XUT.TO"}
    assert all(s.mechanisms for s in core.values())


def test_panels(cfg: Config) -> None:
    sectors = cfg.sectors
    primary = sectors.panel_tickers(sectors.panels.primary)
    assert primary == ["XIC.TO", "XFN.TO", "XEG.TO", "XMA.TO"]
    assert sectors.panel_tickers(sectors.panels.secondary) == [*primary, "XUT.TO"]
    raw = cfg.model_dump()
    raw["sectors"]["panels"]["primary"]["sectors"] = ["typo"]
    with pytest.raises(ValidationError, match="unknown sectors"):
        Config.model_validate(raw)


def test_unresolved_series_is_refused(cfg: Config) -> None:
    unresolved = cfg.series.series["wti"].model_copy(update={"resolved_id": None})
    with pytest.raises(ValueError, match="No verified series ID"):
        unresolved.require_id()


def test_unknown_series_reference_is_rejected(cfg: Config) -> None:
    raw = cfg.model_dump()
    raw["costs"]["risk_free_series"] = "typo"
    with pytest.raises(ValidationError, match="unknown series"):
        Config.model_validate(raw)


def test_change_rule_needs_a_window() -> None:
    with pytest.raises(ValidationError, match="needs window"):
        EventRule(kind="pct_change_above", series="wti", threshold=10)


def test_missing_secret_message_is_actionable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EIA_API_KEY", raising=False)
    monkeypatch.setattr(config, "_streamlit_secret", lambda name: None)
    with pytest.raises(MissingSecretError, match=r"\.env\.example"):
        config.require_secret("EIA_API_KEY")


def test_environment_wins_over_streamlit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "_streamlit_secret", lambda name: "from-streamlit")
    monkeypatch.setenv("EIA_API_KEY", "from-env")
    assert config.require_secret("EIA_API_KEY") == "from-env"
    monkeypatch.delenv("EIA_API_KEY")
    assert config.require_secret("EIA_API_KEY") == "from-streamlit"


def test_absent_streamlit_secrets_file_is_not_an_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CANMACRO_NO_SUCH_KEY", raising=False)
    assert config.get_secret("CANMACRO_NO_SUCH_KEY") is None


def test_revising_series_are_flagged(cfg: Config) -> None:
    flagged = {k for k, s in cfg.series.series.items() if s.revises_retroactively}
    assert flagged == {"unemployment_rate", "gz_spread", "ebp"}
    with pytest.raises(ValidationError, match="vintage_dir is required"):
        SeriesSpec.model_validate(cfg.series.series["ebp"].model_dump() | {"vintage_dir": None})


def test_credit_event_uses_monthly_expanding_deviation(cfg: Config) -> None:
    rule = cfg.events.events[-1].rule
    assert (rule.kind, rule.series, rule.threshold) == ("std_change_above", "gz_spread", 1)
    assert (rule.window, rule.window_unit) == (3, "months")
    assert "13 episodes" in (cfg.events.events[-1].ui_note or "")
    with pytest.raises(ValidationError, match="needs std_of"):
        EventRule.model_validate(rule.model_dump() | {"std_of": None})
