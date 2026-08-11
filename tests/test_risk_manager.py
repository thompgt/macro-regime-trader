"""Tests for the RiskManager capital-preservation gate."""

from __future__ import annotations

import json

from macro_regime_trader.config import Settings, get_settings
from macro_regime_trader.core.risk_manager import RiskManager
from macro_regime_trader.types import Regime, RiskDecision, Signal


def make_signal(target_exposure: float = 0.5) -> Signal:
    return Signal(
        timestamp="2024-01-01",
        regime=Regime.SUSTAINED_BULL,
        target_exposure=target_exposure,
        reason="test signal",
    )


def test_approves_normal_signal_with_no_drawdown(tmp_path):
    rm = RiskManager(base_dir=tmp_path)
    signal = make_signal(0.5)

    decision = rm.validate(signal, current_equity=100_000.0)

    assert decision == RiskDecision(
        approved=True, adjusted_exposure=0.5, reason="approved", locked=False
    )


def test_circuit_breaker_trips_halts_then_resumes(tmp_path):
    settings = get_settings()
    rm = RiskManager(settings=settings, base_dir=tmp_path)
    signal = make_signal(0.5)

    # Establish session baseline.
    first = rm.validate(signal, current_equity=100_000.0)
    assert first.approved is True

    # Drop equity more than circuit_breaker_drawdown_pct (2.5%) from session start.
    drawdown_equity = 100_000.0 * (1 - settings.circuit_breaker_drawdown_pct - 0.01)
    tripped = rm.validate(signal, current_equity=drawdown_equity)
    assert tripped.approved is False
    assert tripped.locked is False
    assert tripped.reason == "circuit_breaker_halt"

    # While halted, every call should be vetoed for circuit_breaker_halt_steps calls,
    # regardless of equity recovering.
    for _ in range(settings.circuit_breaker_halt_steps):
        decision = rm.validate(signal, current_equity=100_000.0)
        assert decision.approved is False
        assert decision.reason == "circuit_breaker_halt"
        assert decision.locked is False

    # Halt window has elapsed; healthy equity should resume approving.
    resumed = rm.validate(signal, current_equity=100_000.0)
    assert resumed.approved is True
    assert resumed.adjusted_exposure == 0.5
    assert resumed.reason == "approved"


def test_kill_switch_trips_and_locks_permanently(tmp_path):
    settings = get_settings()
    rm = RiskManager(settings=settings, base_dir=tmp_path)
    signal = make_signal(0.5)

    peak_equity = 100_000.0
    rm.validate(signal, current_equity=peak_equity)

    crash_equity = peak_equity * (1 - settings.kill_switch_drawdown_pct - 0.01)
    tripped = rm.validate(signal, current_equity=crash_equity)

    assert tripped.approved is False
    assert tripped.locked is True
    assert tripped.reason == "kill_switch_triggered"

    lock_file = tmp_path / settings.lock_file_path
    assert lock_file.exists()
    payload = json.loads(lock_file.read_text())
    assert payload["peak_equity"] == peak_equity
    assert payload["current_equity"] == crash_equity

    # Even if equity fully recovers, the lock must persist for all future calls.
    recovered = rm.validate(signal, current_equity=peak_equity * 2)
    assert recovered.approved is False
    assert recovered.locked is True
    assert recovered.adjusted_exposure == 0.0


def test_fresh_manager_honors_pre_existing_lock_file(tmp_path):
    settings = get_settings()
    lock_file = tmp_path / settings.lock_file_path
    lock_file.write_text(json.dumps({"reason": "kill_switch_triggered", "peak_equity": 100_000.0}))

    rm = RiskManager(settings=settings, base_dir=tmp_path, check_existing_lock=True)
    signal = make_signal(0.5)

    decision = rm.validate(signal, current_equity=100_000.0)

    assert decision.approved is False
    assert decision.locked is True
    assert decision.reason == "system_locked"


def test_circuit_breaker_does_not_deadlock_when_equity_stays_depressed(tmp_path):
    """A breaker that trips must not re-trip forever against a stale baseline.

    Regression test: the session baseline used to be fixed at the first bar's
    equity for the life of the manager, so once equity fell below it the halt
    expired and immediately re-tripped on the next call -- vetoing every
    subsequent bar for the rest of the run.
    """
    settings = get_settings()
    rm = RiskManager(settings=settings, base_dir=tmp_path)
    signal = make_signal(0.5)

    rm.validate(signal, current_equity=100_000.0)

    # Equity drops through the breaker and then simply *stays* there.
    depressed = 100_000.0 * (1 - settings.circuit_breaker_drawdown_pct - 0.01)
    assert rm.validate(signal, current_equity=depressed).reason == "circuit_breaker_halt"
    for _ in range(settings.circuit_breaker_halt_steps):
        rm.validate(signal, current_equity=depressed)

    # Flat-but-depressed equity must be tradeable again once the halt expires.
    decisions = [rm.validate(signal, current_equity=depressed) for _ in range(20)]
    assert any(d.approved for d in decisions), (
        "circuit breaker never resumed: baseline was not rebased on halt expiry"
    )


def test_kill_switch_threshold_sits_beyond_normal_drawdowns():
    """The permanent lock must not fire on drawdowns the strategy expects.

    The lock is irreversible, so a threshold near ordinary behaviour silently
    converts a survivable decline into a dead account for the rest of the run.
    """
    settings = get_settings()
    assert settings.kill_switch_drawdown_pct > 0.40


def test_manager_without_check_existing_lock_ignores_stray_file(tmp_path):
    settings = get_settings()
    lock_file = tmp_path / settings.lock_file_path
    lock_file.write_text(json.dumps({"reason": "kill_switch_triggered", "peak_equity": 100_000.0}))

    rm = RiskManager(settings=settings, base_dir=tmp_path)
    signal = make_signal(0.5)

    decision = rm.validate(signal, current_equity=100_000.0)

    assert decision.approved is True
    assert decision.locked is False


def test_lock_file_defaults_to_the_data_cache_directory(tmp_path):
    """Not the CWD: a backtest run from anywhere used to litter that directory."""
    settings = Settings(data_cache_dir=str(tmp_path / "cache"))
    manager = RiskManager(settings)
    assert manager.lock_file_path == tmp_path / "cache" / settings.lock_file_path


def test_persist_lock_false_locks_in_memory_without_writing_a_file(tmp_path):
    """Simulation must still honour the kill switch, just not leave a file behind."""
    settings = Settings(kill_switch_drawdown_pct=0.10)
    manager = RiskManager(settings, base_dir=tmp_path, persist_lock=False)
    signal = make_signal(1.0)

    manager.validate(signal, current_equity=100_000.0)
    decision = manager.validate(signal, current_equity=80_000.0)

    assert decision.locked
    assert decision.reason == "kill_switch_triggered"
    assert not (tmp_path / settings.lock_file_path).exists()
    # Still permanently vetoed for the rest of the run.
    assert not manager.validate(signal, current_equity=100_000.0).approved


def test_backtest_does_not_write_a_lock_file(tmp_path, monkeypatch):
    """A backtest that trips the kill switch must not drop a file into the CWD."""
    import numpy as np
    import pandas as pd

    from macro_regime_trader.backtest.engine import run_backtest

    monkeypatch.chdir(tmp_path)
    n = 400
    index = pd.date_range("2020-01-01", periods=n, freq="B")
    # Rise, then a relentless grind down. Each bar loses less than the circuit
    # breaker threshold so the breaker cannot rescue the book, but the cumulative
    # decline blows through the kill switch.
    close = np.concatenate(
        [100 * np.cumprod(np.full(200, 1.004)), 100 * 1.004**200 * np.cumprod(np.full(200, 0.985))]
    )
    ohlcv = pd.DataFrame(
        {
            "open": close,
            "high": close * 1.005,
            "low": close * 0.995,
            "close": close,
            "volume": np.full(n, 2_000_000.0),
        },
        index=index,
    )
    settings = Settings(
        data_cache_dir=str(tmp_path / "cache"),
        # Low enough that this decline definitely trips it, so the assertion
        # below is not vacuous.
        kill_switch_drawdown_pct=0.15,
        ema_fast=5,
        ema_slow=10,
        donchian_window=10,
        atr_window=5,
    )

    result = run_backtest(ohlcv, settings)

    # Confirm the kill switch really fired: drawdown passed the threshold and
    # the book is permanently flat afterwards.
    drawdown = result.equity_curve / result.equity_curve.cummax() - 1.0
    assert drawdown.min() < -settings.kill_switch_drawdown_pct
    tripped_at = int(np.argmax(drawdown.to_numpy() < -settings.kill_switch_drawdown_pct))
    assert (result.exposure.iloc[tripped_at + 1 :] == 0.0).all()

    assert not (tmp_path / settings.lock_file_path).exists()
    assert not (tmp_path / "cache" / settings.lock_file_path).exists()
