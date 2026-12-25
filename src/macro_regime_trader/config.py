"""Centralized, environment-overridable configuration for the whole engine."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MRT_", env_file=".env", extra="ignore")

    # Data
    data_cache_dir: str = "data_cache"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    # Risk manager
    starting_balance: float = Field(default=100_000.0, gt=0)
    slippage_pct: float = Field(default=0.0004, ge=0, lt=1)
    # Single-session loss that trips a temporary halt, and how many bars the
    # halt lasts. Sized for daily bars: a >4% one-day loss is a genuine tail
    # event on broad equity indices, and the halt sits out the aftershock.
    circuit_breaker_drawdown_pct: float = Field(default=0.04, gt=0, le=1)
    circuit_breaker_halt_steps: int = Field(default=10, ge=1)
    # Permanent-shutdown threshold. Must sit well beyond the strategy's own
    # expected worst drawdown: because the lock is permanent, a threshold set
    # near normal behaviour turns a survivable drawdown into a dead account for
    # the rest of the run. At 0.35 this fired during ordinary 2008/2020-scale
    # declines and silently pinned exposure to zero for years afterward.
    kill_switch_drawdown_pct: float = Field(default=0.50, gt=0, le=1)
    lock_file_path: str = "TRADING_LOCKED.json"
    # Financing: annualized rate charged on borrowed cash when exposure > 1x,
    # and credited on idle cash. Keeps leverage from being free.
    margin_interest_rate: float = Field(default=0.05, ge=0, le=1)
    # Annualized short rate. Deliberately one number with three jobs, because
    # using different values for them is how idle-cash carry gets booked as
    # alpha: it is credited on idle cash in the broker, credited on idle cash in
    # the benchmarks, and subtracted as the risk-free rate in Sharpe.
    cash_yield_rate: float = Field(default=0.02, gt=-1, le=1)
    # Use the 3-month Treasury yield of each date as that rate instead of the fixed
    # one, with borrowing costing the same margin above it as the two rates above
    # differ by. The fixed rate remains for bars with no yield (before 1990).
    historical_rates: bool = True
    trading_days_per_year: int = Field(default=252, ge=1)

    # Regime engine
    ema_fast: int = Field(default=20, ge=1)
    ema_slow: int = Field(default=50, ge=2)
    volume_zscore_window: int = Field(default=20, ge=2)
    # Long-term trend filter: the primary bull/bear discriminator.
    trend_window: int = Field(default=200, ge=2)
    # Fast re-entry filter. A pure long-term trend filter exits after a
    # drawdown is underway and only re-enters long after the recovery, which
    # is what made this strategy lag through V-shaped rebounds (2018Q4, 2020,
    # 2022). Reclaiming a *rising* short MA re-arms risk far sooner.
    reclaim_window: int = Field(default=20, ge=2)
    # Realized-volatility window and the percentile (of its own trailing
    # history) above which volatility counts as "elevated".
    realized_vol_window: int = Field(default=20, ge=2)
    realized_vol_lookback: int = Field(default=252, ge=2)
    high_vol_percentile: float = Field(default=0.80, ge=0, le=1)
    low_vol_percentile: float = Field(default=0.35, ge=0, le=1)

    # Strategy manager
    donchian_window: int = Field(default=20, ge=1)
    atr_window: int = Field(default=14, ge=1)
    atr_stop_multiplier: float = Field(default=4.0, gt=0)
    # Volatility targeting: exposure scales as target_vol / realized_vol so the
    # strategy carries roughly constant risk instead of constant notional.
    target_annual_vol: float = Field(default=0.16, gt=0)
    # What sizing measures volatility with: "trailing" is the last
    # realized_vol_window days, "har" a forecast. See docs/research.md.
    volatility_model: Literal["trailing", "har"] = "trailing"
    # Drop the gearing while the yield curve has been inverted within the past
    # year. Needs historical_rates. See docs/research.md.
    use_yield_curve: bool = False
    max_leverage: float = Field(default=1.6, gt=0)
    # Gearing applied to the risk-on book. The regime gate earns a materially
    # better Sharpe than buy-and-hold but at lower volatility, so unlevered it
    # trails on raw return; gearing expresses that edge at comparable risk.
    # Only ever applied when the gate is on and after vol de-risking.
    base_leverage: float = Field(default=1.5, gt=0)
    # EWM span used to smooth the volatility scalar. Raw 20-day realized vol is
    # noisy enough that sizing off it directly churns the book daily and
    # de-levers into the bottom of a selloff; smoothing damps both. 1 disables.
    vol_scalar_smoothing: int = Field(default=10, ge=1)
    # How far actual exposure may drift from target (in units of equity) before
    # the broker rebalances. Applied at the broker because only it knows the
    # drift. Wide on purpose: continuously rebalancing a geared position back to
    # a fixed fraction incurs volatility drag and pays slippage every bar for no
    # change in stance. Raising this from 0.08 to 0.25 cut trade count from ~2600
    # to ~90 over a decade of SPY and improved return, Sharpe and drawdown.
    rebalance_band: float = Field(default=0.25, ge=0)
    # Bars to stay flat after a stop-out before re-entry is allowed.
    reentry_cooldown_bars: int = Field(default=5, ge=0)

    # Backtest
    # Walk-forward warmup segment. Must be at least `required_warmup_bars`, or
    # the "out-of-sample" run is not the same strategy: the regime engine
    # relaxes min_periods so short histories still classify, which silently
    # substitutes a shorter trend MA and ranks volatility against a truncated
    # distribution. This was 180 against a 200-bar trend and a 20+252-bar vol
    # rank, so every walk-forward window ran a different engine than the
    # full-sample run it was being compared to.
    train_window: int = Field(default=300, ge=1)
    test_window: int = Field(default=60, ge=1)
    benchmark_dma_window: int = Field(default=200, ge=1)
    # Calendar days of history fetched *before* the requested start date, used
    # purely to warm up indicators. Without it the strategy sits flat for its
    # first ~100 bars while buy-and-hold is invested from bar one, which
    # understates the strategy for reasons that have nothing to do with its
    # signal. ~500 calendar days covers trend_window=200 trading bars.
    warmup_calendar_days: int = Field(default=520, ge=0)
    # Tickers nothing may be tuned on, so that a finished candidate has somewhere
    # unseen to be tested. See research.py.
    holdout_tickers: tuple[str, ...] = ("EWJ", "EWC", "EWZ", "EWH", "MDY")
    # Every configuration evaluated with `mrt backtest`, one JSON object per line.
    trial_log_path: str = "research/trials.jsonl"
    # Toggle for the ATR trailing stop. Off by default: the regime gate, the
    # volatility de-risk scalar, the circuit breaker and the kill switch already
    # cover downside, and stacking a ratchet-only trailing stop on top of them
    # measurably cost both return and Sharpe (it sells dips and re-enters
    # higher). Kept available because it is useful for higher-volatility assets.
    use_atr_stop: bool = False

    @field_validator("log_level", mode="before")
    @classmethod
    def _upper_log_level(cls, value: object) -> object:
        return value.upper() if isinstance(value, str) else value

    @model_validator(mode="after")
    def _check_paired_settings(self) -> Settings:
        """Reject pairs that are each valid alone but contradict one another."""
        if self.ema_fast >= self.ema_slow:
            raise ValueError(f"ema_fast ({self.ema_fast}) must be below ema_slow ({self.ema_slow})")
        if self.low_vol_percentile >= self.high_vol_percentile:
            raise ValueError(
                f"low_vol_percentile ({self.low_vol_percentile}) must be below "
                f"high_vol_percentile ({self.high_vol_percentile})"
            )
        if self.circuit_breaker_drawdown_pct >= self.kill_switch_drawdown_pct:
            raise ValueError(
                f"circuit_breaker_drawdown_pct ({self.circuit_breaker_drawdown_pct}) must be "
                f"below kill_switch_drawdown_pct ({self.kill_switch_drawdown_pct}), or the "
                "permanent lock fires before the temporary halt"
            )
        return self

    @property
    def required_warmup_bars(self) -> int:
        """Bars of history needed before every feature is at full fidelity.

        ``MacroRegimeEngine`` deliberately relaxes ``min_periods`` on its rolling
        windows so a short history still produces labels instead of sitting in
        warmup forever. That is a convenience for exploratory runs, not an
        equivalence: below this many bars the engine is running a *shorter*
        trend MA and ranking realized volatility against a *truncated*
        distribution. Any evaluation that claims to compare like with like --
        walk-forward above all -- has to clear this bar.

        The binding constraint is the volatility rank, which needs
        ``realized_vol_window`` returns before it has a single observation to
        rank and then ``realized_vol_lookback`` of those to rank against.
        """
        return max(
            self.ema_slow,
            self.trend_window,
            self.reclaim_window,
            self.volume_zscore_window,
            self.realized_vol_window + self.realized_vol_lookback,
        )


def get_settings() -> Settings:
    return Settings()
