"""Tests for the locked holdout and the trial log."""

from __future__ import annotations

import pandas as pd
import pytest

from macro_regime_trader.config import Settings
from macro_regime_trader.research import (
    changed_settings,
    check_holdout,
    count_configurations,
    read_trials,
    record_trial,
)

METRICS = {"strategy": {"sharpe_ratio": 1.0}, "buy_and_hold": {"sharpe_ratio": 0.9}}


def _record(settings: Settings, price: float = 100.0) -> None:
    index = pd.bdate_range("2020-01-01", periods=3)
    bars = pd.DataFrame({"close": price}, index=index)
    curves = {"strategy": pd.Series(1.0, index=index)}
    record_trial(
        settings, ticker="spy", mode="full_sample", ohlcv=bars, curves=curves, metrics=METRICS
    )


def test_holdout_is_refused_without_a_reason():
    settings = Settings()
    assert not check_holdout("SPY", settings)
    for reason in (None, "  "):
        with pytest.raises(ValueError, match="locked holdout"):
            check_holdout(" ewj ", settings, reason)
    assert check_holdout("EWJ", settings, "final candidate")


def test_the_same_run_is_logged_once_and_a_new_setting_or_new_data_again():
    settings = Settings()
    _record(settings)
    _record(settings)
    assert len(read_trials(settings)) == 1
    _record(settings, price=101.0)
    changed = settings.model_copy(update={"base_leverage": 1.2})
    _record(changed)
    trials = read_trials(settings)
    assert len(trials) == 3
    assert count_configurations(trials) == 2
    del trials[0]["settings"]["use_yield_curve"]
    assert count_configurations(trials) == 2
    assert changed_settings(trials[-1]["settings"])["base_leverage"] == 1.2


def test_settings_that_do_not_change_the_strategy_are_not_a_new_configuration():
    settings = Settings()
    _record(settings)
    _record(settings.model_copy(update={"log_level": "DEBUG", "data_cache_dir": "elsewhere"}))
    assert len(read_trials(settings)) == 1
