"""Validated settings: YAML config files plus a single resolver for secrets."""

import datetime as dt
import os
from pathlib import Path
from typing import Literal, Self

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field, model_validator

ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT / "config"


class MissingSecretError(RuntimeError):
    """A required API key is not configured."""


class Strict(BaseModel):
    """Base model that rejects unknown keys, so a config typo cannot pass silently."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class History(Strict):
    """An older series that supplies the values before `join_date`."""

    provider: Literal["statcan"]
    series_id: str
    start: dt.date
    join_date: dt.date
    kind: Literal["same_series", "method_change"]
    zero_means_missing: bool
    note: str
    source_url: str


class SeriesSpec(Strict):
    need: str
    provider: Literal["boc", "statcan", "treasury", "eia", "frb"]
    candidate_id: str
    resolved_id: str | None
    frequency: Literal["daily", "monthly"]
    unit: str
    publication_lag_days: int = Field(ge=0)
    revises_retroactively: bool
    vintage_dir: str | None = None
    revision_note: str
    revision_source: str | None
    redistributable: bool
    history: History | None = None

    @model_validator(mode="after")
    def _restated_series_are_archived(self) -> Self:
        if self.revises_retroactively != (self.vintage_dir is not None):
            raise ValueError("vintage_dir is required exactly when revises_retroactively is true")
        return self

    def require_id(self) -> str:
        """Return the verified ID, refusing to fall back to the unverified candidate."""
        if self.resolved_id is None:
            raise ValueError(f"No verified series ID for: {self.need}. Run verify_series.py.")
        return self.resolved_id


class SeriesConfig(Strict):
    series: dict[str, SeriesSpec]


class Component(Strict):
    name: str
    inputs: list[str] = Field(min_length=1)
    transform: Literal["level", "difference", "change", "yoy", "yoy_change"]
    months: int | None = Field(default=None, gt=0)
    sign: Literal[-1, 1]


class Composites(Strict):
    growth: list[Component]
    inflation: list[Component]


class Regime(Strict):
    id: str
    label: str
    growth: Literal[-1, 1]
    inflation: Literal[-1, 1]


class InversionFlag(Strict):
    greater: str
    lesser: str


class RegimeFlags(Strict):
    curve_inverted: InversionFlag


class RegimeConfig(Strict):
    zscore_window: Literal["expanding"]
    zscore_start: dt.date
    robustness_zscore_start: dt.date
    zscore_min_months: int = Field(ge=24)
    min_dwell_months: int = Field(ge=1)
    min_observations_warning: int = Field(gt=0)
    composites: Composites
    regimes: list[Regime]
    flags: RegimeFlags

    @model_validator(mode="after")
    def _covers_every_quadrant(self) -> Self:
        if len(self.regimes) != 4 or len({(r.growth, r.inflation) for r in self.regimes}) != 4:
            raise ValueError("regimes must cover each growth/inflation quadrant exactly once")
        return self


class EventRule(Strict):
    kind: Literal[
        "step_up",
        "step_down",
        "crosses_above",
        "crosses_below",
        "pct_change_above",
        "pct_change_below",
        "std_change_above",
    ]
    series: str
    threshold: float | None = None
    window: int | None = Field(default=None, gt=0)
    window_unit: Literal["trading_days", "months"] | None = None
    std_of: Literal["change", "level"] | None = None
    min_history: int | None = Field(default=None, gt=1)

    @model_validator(mode="after")
    def _has_needed_parameters(self) -> Self:
        if not self.kind.startswith("step_") and self.threshold is None:
            raise ValueError(f"{self.kind} needs a threshold")
        if "change" in self.kind and (self.window is None or self.window_unit is None):
            raise ValueError(f"{self.kind} needs window and window_unit")
        if self.kind == "std_change_above" and (self.std_of is None or self.min_history is None):
            raise ValueError(f"{self.kind} needs std_of and min_history")
        return self


class Event(Strict):
    id: str
    name: str
    rule: EventRule
    mechanism: str
    ui_note: str | None = None


class EventConfig(Strict):
    derived: dict[str, str]
    horizons_months: list[int]
    rearm_trading_days: int = Field(ge=1)
    events: list[Event]


class Mechanism(Strict):
    driver: str
    direction: Literal["positive", "negative", "mixed"]
    mechanism: str
    source: str | None


class Sector(Strict):
    ticker: str
    optional: bool
    mechanisms: list[Mechanism]


class Benchmark(Strict):
    ticker: str
    name: str


class Panel(Strict):
    """A fixed set of sectors studied from a fixed date."""

    start: dt.date
    sectors: list[str] = Field(min_length=1)


class Panels(Strict):
    primary: Panel
    secondary: Panel


class SectorConfig(Strict):
    price_provider: Literal["yahoo"]
    max_nav_gap: float = Field(gt=0)
    panels: Panels
    benchmark: Benchmark
    sectors: dict[str, Sector]

    @model_validator(mode="after")
    def _panel_sectors_exist(self) -> Self:
        named = {*self.panels.primary.sectors, *self.panels.secondary.sectors}
        if unknown := named - set(self.sectors):
            raise ValueError(f"panels refer to unknown sectors: {sorted(unknown)}")
        return self

    def panel_tickers(self, panel: Panel) -> list[str]:
        """The benchmark first, then the panel's sectors."""
        return [self.benchmark.ticker, *(self.sectors[s].ticker for s in panel.sectors)]

    def tickers(self, *, optional: bool = True) -> list[str]:
        """The benchmark first, then the sectors."""
        chosen = [s.ticker for s in self.sectors.values() if optional or not s.optional]
        return [self.benchmark.ticker, *chosen]


class ProviderTerms(Strict):
    name: str
    hosts: list[str]
    terms_url: str
    terms_reviewed: dt.date | None
    automated_access: Literal["permitted", "not_addressed", "prohibited"]
    owner_exception: str | None = None
    finding: str


class ProviderConfig(Strict):
    providers: dict[str, ProviderTerms]


class InterMeetingMove(Strict):
    date: dt.date
    note: str


class Announcements(Strict):
    source_url: str
    before_fixed_dates: list[dt.date]
    scheduled: list[list[dt.date]]
    inter_meeting: list[InterMeetingMove]

    def all_dates(self) -> list[dt.date]:
        fixed = [d for year in self.scheduled for d in year]
        return sorted([*self.before_fixed_dates, *fixed, *(m.date for m in self.inter_meeting)])


class Split(Strict):
    ticker: str
    date: dt.date
    ratio: float = Field(gt=0)
    source_url: str


class ReinvestedDistribution(Strict):
    ticker: str
    date: dt.date
    amount: float = Field(gt=0)
    source_url: str


class CashDistributions(Strict):
    month: dt.date
    source_url: str
    amounts: dict[str, float]


class CorporateActions(Strict):
    splits: list[Split]
    reinvested_distributions: list[ReinvestedDistribution]
    cash_distributions: list[CashDistributions] = Field(min_length=1)


class Correction(Strict):
    """One documented provider defect."""

    provider: str
    ticker: str
    date: dt.date
    reported_factor: float = Field(gt=0)
    correct_factor: float = Field(gt=0)
    issuer_evidence: str
    source_url: str
    fix: str


class CorrectionConfig(Strict):
    corrections: list[Correction]


class Recession(Strict):
    peak: dt.date
    trough: dt.date


class CycleConfig(Strict):
    source: str
    source_url: str
    checked: dt.date
    note: str
    recessions: list[Recession]


class ExecutionTiming(Strict):
    """The governing mode for each kind of signal. Price signals may never use same_close."""

    price: Literal["next_close"]
    macro: Literal["same_close", "next_close"]


class CostConfig(Strict):
    transaction_cost_bps: float = Field(ge=0)
    transaction_cost_bps_range: tuple[float, float]
    borrow_cost_annual: float = Field(ge=0)
    short_rebate_share: float = Field(ge=0, le=1)
    execution_timing: ExecutionTiming
    max_gross_exposure: float = Field(gt=0)
    trading_days_per_year: int = Field(gt=0)
    risk_free_series: str
    rebalance: Literal["first_trading_day_of_month", "daily", "never"]
    random_seed: int


class Lookbacks(Strict):
    first: int = Field(ge=2)
    last: int
    step: int = Field(gt=0)

    def values(self) -> list[int]:
        return list(range(self.first, self.last + 1, self.step))


class TrendFamily(Strict):
    family: str
    lookback_days: Lookbacks


class LabConfig(Strict):
    family: str
    hold_months: list[int] = Field(min_length=2)
    average_days: list[int]
    average_months: int = Field(ge=2)
    rsi_days: int = Field(ge=2)
    rsi_high: int = Field(gt=50, lt=100)
    rsi_low: int = Field(gt=0, lt=50)
    interactive_resamples: int = Field(ge=500)


class SharperConfig(Strict):
    path_days: list[int] = Field(min_length=1)
    widest_path: float = Field(gt=0, lt=100)
    min_signed_share: float = Field(gt=0, le=100)
    away_days: list[int] = Field(min_length=1)
    start_by: dt.date


class LiveConfig(Strict):
    strategy: dict[str, object] | None  # validated by canmacro.live.signals
    panel: Literal["primary", "secondary"]
    checkpoints: list[int] = Field(min_length=1)
    min_active_days: int = Field(ge=1)
    sharper: SharperConfig
    min_tracking_days: int = Field(ge=2)


class NewsFeed(Strict):
    id: str
    name: str
    provider: str
    url: str


class NewsDriver(Strict):
    keywords: list[str] = Field(min_length=1)
    sectors: list[str] = Field(min_length=1)


class NewsLLM(Strict):
    provider: Literal["anthropic", "openai"]
    model: str
    max_output_tokens: int = Field(gt=0)
    max_input_headlines: int = Field(gt=0)
    blocklist: list[str] = Field(min_length=1)


class NewsConfig(Strict):
    feeds: list[NewsFeed] = Field(min_length=1)
    max_headlines_per_feed: int = Field(gt=0)
    drivers: dict[str, NewsDriver]
    llm: NewsLLM


class ValidationConfig(Strict):
    min_train_months: int = Field(ge=60)
    test_months: int = Field(ge=1)
    cscv_blocks: int = Field(ge=2, multiple_of=2)
    resamples: int = Field(ge=1000)
    max_pbo: float = Field(gt=0, lt=1)
    overfit_pbo: float = Field(gt=0, le=1)
    min_deflated_sharpe: float = Field(gt=0, lt=1)
    max_p_value: float = Field(gt=0, lt=1)
    trend: TrendFamily
    lab: LabConfig


class Config(Strict):
    """Every config file, cross-checked so no rule names a series that does not exist."""

    series: SeriesConfig
    regimes: RegimeConfig
    events: EventConfig
    sectors: SectorConfig
    costs: CostConfig
    validation: ValidationConfig
    live: LiveConfig
    providers: ProviderConfig
    announcements: Announcements
    actions: CorporateActions
    corrections: CorrectionConfig
    cycles: CycleConfig
    news: NewsConfig

    @model_validator(mode="after")
    def _series_references_exist(self) -> Self:
        known = set(self.series.series)
        composites = self.regimes.composites
        used = {i for c in composites.growth + composites.inflation for i in c.inputs}
        used |= {
            self.regimes.flags.curve_inverted.greater,
            self.regimes.flags.curve_inverted.lesser,
        }
        used.add(self.costs.risk_free_series)
        used |= {e.rule.series for e in self.events.events} - set(self.events.derived)
        if missing := used - known:
            raise ValueError(f"config refers to unknown series: {sorted(missing)}")
        sources: set[str] = {s.provider for s in self.series.series.values()}
        sources |= {self.sectors.price_provider, *(f.provider for f in self.news.feeds)}
        if unlisted := sources - set(self.providers.providers):
            raise ValueError(f"providers.yaml has no terms entry for: {sorted(unlisted)}")
        unknown_sectors = {s for d in self.news.drivers.values() for s in d.sectors} - set(
            self.sectors.sectors
        )
        if unknown_sectors:
            raise ValueError(f"news.yaml drivers name unknown sectors: {sorted(unknown_sectors)}")
        return self


def load_config(config_dir: Path = CONFIG_DIR) -> Config:
    """Load and validate every YAML file."""
    raw = {
        name: yaml.safe_load((config_dir / f"{name}.yaml").read_text(encoding="utf-8"))
        for name in Config.model_fields
    }
    return Config.model_validate(raw)


def load_local_env(path: Path = ROOT / ".env") -> None:
    """Load `.env` for local scripts. The Streamlit app must never call this."""
    load_dotenv(path, override=False)


def _streamlit_secret(name: str) -> str | None:
    import streamlit as st
    from streamlit.errors import StreamlitSecretNotFoundError

    try:
        value = st.secrets.get(name)
    except StreamlitSecretNotFoundError:
        return None
    return str(value) if value else None


def get_secret(name: str) -> str | None:
    """Return a secret from the environment, then `st.secrets`, else None."""
    return os.environ.get(name) or _streamlit_secret(name)


def require_secret(name: str) -> str:
    """Return a secret or fail with instructions for setting it."""
    value = get_secret(name)
    if value is None:
        raise MissingSecretError(
            f"{name} is not set. Locally, copy .env.example to .env and fill it in. "
            "On GitHub Actions, add it as a repository secret. "
            "On Streamlit Community Cloud, add it under the app's Secrets settings."
        )
    return value
