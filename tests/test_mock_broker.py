"""Tests for the stateful MockBroker simulation."""

from __future__ import annotations

import pandas as pd
import pytest

from macro_regime_trader.config import Settings
from macro_regime_trader.simulation.mock_broker import MockBroker


@pytest.fixture
def settings() -> Settings:
    return Settings(starting_balance=100_000.0, slippage_pct=0.0004)


def test_initial_state(settings: Settings) -> None:
    broker = MockBroker(settings=settings)
    assert broker.cash == settings.starting_balance
    assert broker.position_qty == 0.0
    assert broker.stop_price is None
    assert broker.equity_curve == []
    assert broker.ledger.empty


def test_buy_to_full_exposure_applies_slippage(settings: Settings) -> None:
    broker = MockBroker(settings=settings)
    price = 100.0
    fill = broker.step(
        timestamp=pd.Timestamp("2024-01-01"),
        price=price,
        approved_exposure=1.0,
        stop_price=None,
    )

    assert fill.side == "buy"
    assert fill.quantity > 0.0
    # Slippage on a buy makes the effective fill price worse (higher) than raw price.
    assert fill.price > price
    assert fill.slippage_cost > 0.0

    # Position should now represent (approximately) full exposure of starting equity.
    assert broker.position_qty == pytest.approx(fill.quantity)
    assert broker.cash < settings.starting_balance
    # Cash spent should consume the whole balance, including the one bar of
    # yield credited on the starting cash before the trade was placed.
    assert fill.financing > 0.0
    opening_cash = settings.starting_balance + fill.financing
    assert broker.cash == pytest.approx(opening_cash - fill.quantity * fill.price)
    assert broker.cash == pytest.approx(0.0, abs=1e-6)


def test_round_trip_buy_then_sell_costs_slippage(settings: Settings) -> None:
    broker = MockBroker(settings=settings)
    price = 100.0

    broker.step(
        timestamp=pd.Timestamp("2024-01-01"),
        price=price,
        approved_exposure=1.0,
        stop_price=None,
    )
    equity_after_buy = broker.total_equity(price)

    sell_fill = broker.step(
        timestamp=pd.Timestamp("2024-01-02"),
        price=price,
        approved_exposure=0.0,
        stop_price=None,
    )

    assert sell_fill.side == "sell"
    assert broker.position_qty == pytest.approx(0.0, abs=1e-9)
    # Effective sell price should be worse (lower) than raw price due to slippage.
    assert sell_fill.price < price

    # Round trip at an unchanged price should cost roughly the slippage, not be exact.
    assert broker.cash < equity_after_buy
    assert broker.cash == pytest.approx(equity_after_buy, rel=0.001)
    assert broker.cash == pytest.approx(
        settings.starting_balance * (1 - 2 * settings.slippage_pct), rel=0.01
    )


def test_trailing_stop_forces_liquidation_regardless_of_exposure(settings: Settings) -> None:
    broker = MockBroker(settings=settings)
    entry_price = 100.0

    # Enter a full position and set an initial trailing stop below entry.
    broker.step(
        timestamp=pd.Timestamp("2024-01-01"),
        price=entry_price,
        approved_exposure=1.0,
        stop_price=90.0,
    )
    assert broker.stop_price == 90.0
    assert broker.position_qty > 0.0

    # Next bar: price breaches the stop. Even though approved_exposure says
    # to stay fully invested, the stop should force a full liquidation.
    breach_price = 85.0
    fill = broker.step(
        timestamp=pd.Timestamp("2024-01-02"),
        price=breach_price,
        approved_exposure=1.0,
        stop_price=None,
    )

    assert fill.side == "sell"
    assert broker.position_qty == pytest.approx(0.0, abs=1e-9)
    assert broker.stop_price is None
    assert fill.price < breach_price  # slippage on the forced sell


def test_stop_ratchets_up_and_never_loosens(settings: Settings) -> None:
    broker = MockBroker(settings=settings)

    broker.step(
        timestamp=pd.Timestamp("2024-01-01"),
        price=100.0,
        approved_exposure=1.0,
        stop_price=90.0,
    )
    assert broker.stop_price == 90.0

    # Price rises, stop should ratchet up.
    broker.step(
        timestamp=pd.Timestamp("2024-01-02"),
        price=110.0,
        approved_exposure=1.0,
        stop_price=100.0,
    )
    assert broker.stop_price == 100.0

    # A lower proposed stop should not loosen the existing (higher) stop.
    broker.step(
        timestamp=pd.Timestamp("2024-01-03"),
        price=115.0,
        approved_exposure=1.0,
        stop_price=95.0,
    )
    assert broker.stop_price == 100.0


def test_hold_when_no_delta_needed(settings: Settings) -> None:
    broker = MockBroker(settings=settings)

    # Zero exposure requested against a flat (all-cash) book requires no trade
    # in either step, regardless of price movement.
    first = broker.step(
        timestamp=pd.Timestamp("2024-01-01"),
        price=100.0,
        approved_exposure=0.0,
        stop_price=None,
    )
    fill = broker.step(
        timestamp=pd.Timestamp("2024-01-02"),
        price=105.0,
        approved_exposure=0.0,
        stop_price=None,
    )

    assert first.side == "hold"
    assert fill.side == "hold"
    assert fill.quantity == 0.0
    assert fill.slippage_cost == 0.0


def test_ledger_and_equity_curve_grow_one_per_step(settings: Settings) -> None:
    broker = MockBroker(settings=settings)

    steps = [
        (pd.Timestamp("2024-01-01"), 100.0, 0.5, None),
        (pd.Timestamp("2024-01-02"), 102.0, 1.0, 90.0),
        (pd.Timestamp("2024-01-03"), 98.0, 1.0, 95.0),
    ]

    for i, (ts, price, exposure, stop) in enumerate(steps, start=1):
        broker.step(timestamp=ts, price=price, approved_exposure=exposure, stop_price=stop)
        assert len(broker.equity_curve) == i
        assert len(broker.ledger) == i

    ledger = broker.ledger
    assert list(ledger.columns) == [
        "timestamp",
        "side",
        "quantity",
        "price",
        "slippage_cost",
        "financing",
        "reason",
        "equity_after",
    ]
    assert len(ledger) == len(steps)


def _free_broker() -> MockBroker:
    """No slippage, so that amounts are round."""
    return MockBroker(settings=Settings(starting_balance=10_000.0, slippage_pct=0.0))


def test_wiped_out_account_sells_everything_and_stays_closed() -> None:
    broker = _free_broker()
    broker.step("day 1", 100.0, 1.5, None, 0.0)

    # Falling 70% loses 105% of the account, so some of the loan is never repaid.
    fill = broker.step("day 2", 30.0, 1.5, None, 0.0)
    assert fill.side == "sell"
    assert broker.position_qty == 0.0
    debt = broker.total_equity(30.0)
    assert debt < 0.0

    # Nothing is left to trade with, and a growing debt would look like a gain.
    for price in (60.0, 200.0):
        fill = broker.step("later", price, 1.5, 20.0, 0.05)
        assert (fill.side, fill.financing) == ("hold", 0.0)
        assert broker.total_equity(price) == debt
        assert broker.stop_price is None


def test_large_fall_that_leaves_some_equity_never_goes_short() -> None:
    broker = _free_broker()
    broker.step("day 1", 100.0, 1.5, None, 0.0)
    broker.step("day 2", 35.0, 1.5, None, 0.0)
    assert broker.position_qty > 0.0
    assert broker.total_equity(35.0) > 0.0


def test_stop_does_not_outlive_its_position() -> None:
    broker = _free_broker()
    broker.step("day 1", 100.0, 1.0, 95.0, 0.0)
    broker.step("day 2", 97.0, 0.0, None, 0.0)
    assert broker.stop_price is None

    broker.step("day 3", 80.0, 1.0, 75.0, 0.0)
    assert broker.stop_price == 75.0
    assert broker.step("day 4", 81.0, 1.0, 76.0, 0.0).reason == ""


def test_full_exit_leaves_no_fraction_of_a_share(settings: Settings) -> None:
    broker = MockBroker(settings=settings)
    for price in (101.37, 97.11, 103.93, 88.07):
        broker.step("buy", price, 0.7, None)
        broker.step("sell", price * 1.013, 0.0, None)
        assert broker.position_qty == 0.0
