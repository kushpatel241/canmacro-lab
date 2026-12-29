"""Transaction and borrowing costs, and what cash raised by shorting earns."""

from dataclasses import dataclass, replace
from typing import Self

from canmacro.config import CostConfig


@dataclass(frozen=True)
class CostModel:
    transaction_rate: float  # share of portfolio value per unit of one-way turnover
    borrow_daily: float  # charged each day on the value of short positions
    rebate_share: float = 0.0  # share of the risk-free rate earned on short-sale proceeds

    @classmethod
    def from_config(cls, config: CostConfig, transaction_bps: float | None = None) -> Self:
        bps = config.transaction_cost_bps if transaction_bps is None else transaction_bps
        low, high = config.transaction_cost_bps_range
        if not low <= bps <= high:
            raise ValueError(f"transaction cost must be between {low} and {high} basis points")
        return cls(
            bps / 1e4,
            config.borrow_cost_annual / config.trading_days_per_year,
            config.short_rebate_share,
        )

    def before_costs(self) -> Self:
        """No fees. The rebate stays, because it is an assumption about returns, not a cost."""
        return replace(self, transaction_rate=0.0, borrow_daily=0.0)


FREE = CostModel(0.0, 0.0)
