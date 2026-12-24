"""Settings come from environment variables, so bad values must fail at load."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from macro_regime_trader.config import Settings


@pytest.mark.parametrize(
    "bad",
    [
        {"starting_balance": -5},
        {"slippage_pct": 3},
        {"max_leverage": -1},
        {"trading_days_per_year": 0},
        {"test_window": 0},
        {"log_level": "LOUD"},
        {"ema_fast": 90, "ema_slow": 5},
        {"low_vol_percentile": 0.9, "high_vol_percentile": 0.8},
        {"circuit_breaker_drawdown_pct": 0.5, "kill_switch_drawdown_pct": 0.2},
    ],
)
def test_impossible_settings_are_rejected(bad):
    with pytest.raises(ValidationError):
        Settings(**bad)


def test_log_level_is_case_insensitive():
    assert Settings(log_level="info").log_level == "INFO"


def test_environment_values_are_checked(monkeypatch):
    monkeypatch.setenv("MRT_SLIPPAGE_PCT", "-0.1")
    with pytest.raises(ValidationError, match="slippage_pct"):
        Settings()
