"""Transaction and borrowing costs."""

from dataclasses import dataclass
from typing import Self

from canmacro.config import CostConfig


@dataclass(frozen=True)
class CostModel:
    transaction_rate: float  # share of portfolio value per unit of one-way turnover
    borrow_daily: float  # charged each day on the value of short positions

    @classmethod
    def from_config(cls, config: CostConfig, transaction_bps: float | None = None) -> Self:
        bps = config.transaction_cost_bps if transaction_bps is None else transaction_bps
        low, high = config.transaction_cost_bps_range
        if not low <= bps <= high:
            raise ValueError(f"transaction cost must be between {low} and {high} basis points")
        return cls(bps / 1e4, config.borrow_cost_annual / config.trading_days_per_year)


FREE = CostModel(0.0, 0.0)
