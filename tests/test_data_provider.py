"""Tests for YFinanceProvider caching and normalization behavior.

No real network calls are made: a fake downloader stands in for
``yfinance.download`` and returns small synthetic DataFrames shaped like
yfinance's real output (including its MultiIndex-columns variant).
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from macro_regime_trader.data.yfinance_provider import YFinanceProvider


def _simple_frame() -> pd.DataFrame:
    index = pd.to_datetime(["2024-01-03", "2024-01-02", "2024-01-01"])
    return pd.DataFrame(
        {
            "Open": [102.0, 101.0, 100.0],
            "High": [103.0, 102.0, 101.0],
            "Low": [99.0, 98.0, 97.0],
            "Close": [101.5, 100.5, 99.5],
            "Volume": [1000, 1100, 1200],
        },
        index=index,
    )


def _multiindex_frame(ticker: str = "AAPL") -> pd.DataFrame:
    df = _simple_frame()
    df.columns = pd.MultiIndex.from_product([df.columns, [ticker]])
    return df


class FakeDownloader:
    def __init__(self, frame_factory) -> None:
        self.frame_factory = frame_factory
        self.call_count = 0

    def __call__(
        self, ticker, start=None, end=None, interval="1d", progress=False, auto_adjust=True
    ):
        self.call_count += 1
        return self.frame_factory()


def test_first_call_writes_cache_and_returns_normalized_frame(tmp_path):
    downloader = FakeDownloader(_simple_frame)
    provider = YFinanceProvider(cache_dir=tmp_path, downloader=downloader)

    result = provider.get_ohlcv("AAPL", start="2024-01-01", end="2024-01-05", interval="1d")

    assert list(result.columns) == ["open", "high", "low", "close", "volume"]
    assert isinstance(result.index, pd.DatetimeIndex)
    assert result.index.tz is None
    assert result.index.is_monotonic_increasing
    assert result.dtypes.apply(lambda d: d.type == np.float64).all()
    assert downloader.call_count == 1

    cache_files = list(tmp_path.glob("*.parquet"))
    assert len(cache_files) == 1


def test_second_call_uses_cache_without_calling_downloader(tmp_path):
    downloader = FakeDownloader(_simple_frame)
    provider = YFinanceProvider(cache_dir=tmp_path, downloader=downloader)

    first = provider.get_ohlcv("AAPL", start="2024-01-01", end="2024-01-05", interval="1d")
    second = provider.get_ohlcv("AAPL", start="2024-01-01", end="2024-01-05", interval="1d")

    assert downloader.call_count == 1
    pd.testing.assert_frame_equal(first, second)


def test_empty_or_none_downloader_result_raises_value_error(tmp_path):
    provider_none = YFinanceProvider(cache_dir=tmp_path, downloader=FakeDownloader(lambda: None))
    with pytest.raises(ValueError):
        provider_none.get_ohlcv("BADTICKER", start="2024-01-01", end="2024-01-05")

    provider_empty = YFinanceProvider(
        cache_dir=tmp_path / "other", downloader=FakeDownloader(lambda: pd.DataFrame())
    )
    with pytest.raises(ValueError):
        provider_empty.get_ohlcv("BADTICKER", start="2024-01-01", end="2024-01-05")


def test_multiindex_columns_are_flattened_and_normalized(tmp_path):
    downloader = FakeDownloader(_multiindex_frame)
    provider = YFinanceProvider(cache_dir=tmp_path, downloader=downloader)

    result = provider.get_ohlcv("AAPL", start="2024-01-01", end="2024-01-05", interval="1d")

    assert list(result.columns) == ["open", "high", "low", "close", "volume"]
    assert result.index.is_monotonic_increasing
    assert result.loc["2024-01-01", "close"] == 99.5
    assert result.loc["2024-01-03", "close"] == 101.5


# -- Cache freshness ------------------------------------------------------


def test_unbounded_request_refetches_on_a_new_day(tmp_path):
    """`end=None` means "up to now", and "now" moves.

    The cache key used to be the literal string "latest", which made the first
    fetch permanent: every later run returned the same frozen frame no matter
    how many new bars existed, and a months-stale cache looked exactly like a
    fresh one.
    """
    calls = []
    today = {"value": date(2026, 8, 10)}

    def downloader(ticker, **kwargs):
        calls.append(kwargs)
        return _simple_frame()

    provider = YFinanceProvider(
        cache_dir=tmp_path, downloader=downloader, today=lambda: today["value"]
    )

    provider.get_ohlcv("SPY", start="2020-01-01")
    provider.get_ohlcv("SPY", start="2020-01-01")
    assert len(calls) == 1  # same day -> cache hit

    today["value"] = date(2026, 8, 11)
    provider.get_ohlcv("SPY", start="2020-01-01")
    assert len(calls) == 2  # new day -> refetch

    # Yesterday's snapshot is kept, so an old run stays reproducible.
    assert (tmp_path / "SPY_2020-01-01_latest-2026-08-10_1d.parquet").exists()
    assert (tmp_path / "SPY_2020-01-01_latest-2026-08-11_1d.parquet").exists()


def test_bounded_request_key_is_stable_across_days(tmp_path):
    """An explicit end date fully determines the window, so it never expires."""
    calls = []

    def downloader(ticker, **kwargs):
        calls.append(kwargs)
        return _simple_frame()

    for day in (date(2026, 8, 10), date(2026, 8, 30)):
        provider = YFinanceProvider(
            cache_dir=tmp_path, downloader=downloader, today=lambda d=day: d
        )
        provider.get_ohlcv("SPY", start="2020-01-01", end="2020-06-01")

    assert len(calls) == 1
    assert (tmp_path / "SPY_2020-01-01_2020-06-01_1d.parquet").exists()


def test_window_that_has_not_ended_is_refetched_the_next_day(tmp_path):
    """An end date of today or later is as open-ended as no end date at all."""
    today = {"value": date(2026, 8, 10)}
    downloader = FakeDownloader(_simple_frame)
    provider = YFinanceProvider(
        cache_dir=tmp_path, downloader=downloader, today=lambda: today["value"]
    )

    for end in ("2026-08-10", "2026-12-31"):
        before = downloader.call_count
        provider.get_ohlcv("SPY", start="2020-01-01", end=end)
        provider.get_ohlcv("SPY", start="2020-01-01", end=end)
        assert downloader.call_count == before + 1

    today["value"] = date(2026, 8, 11)
    before = downloader.call_count
    provider.get_ohlcv("SPY", start="2020-01-01", end="2026-12-31")
    assert downloader.call_count == before + 1


# -- Input and data checks ------------------------------------------------


def test_todays_unfinished_bar_is_excluded(tmp_path):
    provider = YFinanceProvider(
        cache_dir=tmp_path,
        downloader=FakeDownloader(_simple_frame),
        today=lambda: date(2024, 1, 3),
    )
    result = provider.get_ohlcv("SPY", start="2024-01-01")
    assert result.index[-1] == pd.Timestamp("2024-01-02")


@pytest.mark.parametrize("ticker", ["../../evil", "a/b", "a\\b", "", "..", "C:evil"])
def test_ticker_that_could_leave_the_cache_folder_is_rejected(tmp_path, ticker):
    downloader = FakeDownloader(_simple_frame)
    provider = YFinanceProvider(cache_dir=tmp_path, downloader=downloader)
    with pytest.raises(ValueError, match="ticker"):
        provider.get_ohlcv(ticker, start="2024-01-01")
    assert downloader.call_count == 0


@pytest.mark.parametrize("ticker", ["^GSPC", "BTC-USD", "EURUSD=X", "BP.L", "0700.HK", "spy"])
def test_real_ticker_formats_are_accepted(tmp_path, ticker):
    provider = YFinanceProvider(cache_dir=tmp_path, downloader=FakeDownloader(_simple_frame))
    assert len(provider.get_ohlcv(ticker, start="2024-01-01")) == 3


@pytest.mark.parametrize("interval", ["1wk", "1mo", "1h"])
def test_intervals_the_engine_cannot_annualize_are_rejected(tmp_path, interval):
    provider = YFinanceProvider(cache_dir=tmp_path, downloader=FakeDownloader(_simple_frame))
    with pytest.raises(ValueError, match="interval"):
        provider.get_ohlcv("SPY", start="2024-01-01", interval=interval)


@pytest.mark.parametrize(
    ("start", "end"), [("../x", None), ("2024-01-01", "soon"), ("2024-02-01", "2024-01-01")]
)
def test_bad_dates_are_rejected(tmp_path, start, end):
    provider = YFinanceProvider(cache_dir=tmp_path, downloader=FakeDownloader(_simple_frame))
    with pytest.raises(ValueError, match="start|end"):
        provider.get_ohlcv("SPY", start=start, end=end)


def test_bad_download_is_rejected_and_never_cached(tmp_path):
    provider = YFinanceProvider(
        cache_dir=tmp_path,
        downloader=FakeDownloader(lambda: _simple_frame().replace({"Close": {100.5: np.nan}})),
    )
    with pytest.raises(ValueError, match="2024-01-02"):
        provider.get_ohlcv("SPY", start="2024-01-01")
    assert not list(tmp_path.glob("*.parquet"))
