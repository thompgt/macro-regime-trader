"""YFinance-backed implementation of the DataProvider protocol.

Fetches historical OHLCV data via the ``yfinance`` package and transparently
caches results to disk as parquet files so repeated backtests / regime
computations over the same (ticker, start, end, interval) window never hit
the network twice.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf

from macro_regime_trader.config import get_settings
from macro_regime_trader.data.validation import REQUIRED_COLUMNS, validate_ohlcv

# Lookbacks and annualization throughout the engine are expressed in daily bars.
# Any other interval would run, and report a Sharpe that is simply wrong.
SUPPORTED_INTERVALS = ("1d",)

# Covers equities, indices (^GSPC), FX (EURUSD=X), futures (ES=F), crypto
# (BTC-USD) and foreign listings (BP.L). Excludes path separators, because the
# ticker becomes part of the cache file name.
_TICKER_PATTERN = re.compile(r"[A-Z0-9^][A-Z0-9.^=_-]*")

Downloader = Callable[..., pd.DataFrame]


def market_today() -> date:
    """Today's date in New York, the reference for which bars are finished.

    A bar dated before this is complete on every major exchange: New York is the
    last of them to reach midnight. The user's local date is not safe, since it
    can already be tomorrow while New York is still trading. The price of having
    no exchange calendar is that a bar only becomes visible at the next New York
    midnight, not at its own close.
    """
    return datetime.now(ZoneInfo("America/New_York")).date()


class YFinanceProvider:
    """DataProvider implementation backed by ``yfinance``, with an on-disk parquet cache.

    Caching behavior
    -----------------
    ``get_ohlcv`` derives a deterministic cache file path from the
    ``(ticker, start, end, interval)`` arguments:
    ``{cache_dir}/{ticker}_{start}_{end}_{interval}.parquet``.

    If that file already exists it is loaded from disk and returned directly,
    with *no* network call made. Otherwise the injected ``downloader`` is
    invoked, the result is normalized to the required OHLCV schema, written
    to that cache path (creating ``cache_dir`` if necessary), and returned.

    **Unfinished windows expire daily.** With ``end=None``, or an end date that
    has not passed yet, more bars will appear later. Such a request is cached
    under its fetch date (``latest-2026-08-10``, ``2026-12-31-asof-2026-08-10``),
    so a same-day rerun is a cache hit and the next day refetches. Older files
    are left in place, so an old run stays reproducible from its own snapshot.
    Only a window whose end date has passed is cached permanently.

    **Today's bar is never returned**, because it may still be trading. See
    :func:`market_today`.
    """

    def __init__(
        self,
        cache_dir: str | os.PathLike[str] | None = None,
        downloader: Downloader | None = None,
        today: Callable[[], date] | None = None,
    ) -> None:
        self.cache_dir = Path(cache_dir if cache_dir is not None else get_settings().data_cache_dir)
        self._downloader: Downloader = downloader if downloader is not None else yf.download
        self._today: Callable[[], date] = today if today is not None else market_today

    def _cache_path(self, ticker: str, start: str, end: str | None, interval: str) -> Path:
        today = self._today().isoformat()
        if end is None:
            end_part = f"latest-{today}"
        elif end < today:
            end_part = end
        else:
            end_part = f"{end}-asof-{today}"
        filename = f"{ticker}_{start}_{end_part}_{interval}.parquet"
        return self.cache_dir / filename

    @staticmethod
    def _normalize(df: pd.DataFrame, ticker: str) -> pd.DataFrame:
        df = df.copy()

        # Flatten yfinance's MultiIndex columns (e.g. ('Close', 'AAPL')) for a single ticker.
        if isinstance(df.columns, pd.MultiIndex):
            # Try to find the level that holds field names like Open/High/Low/Close/Volume.
            level0 = [str(v) for v in df.columns.get_level_values(0)]
            if any(v.lower() in REQUIRED_COLUMNS for v in level0):
                df.columns = df.columns.get_level_values(0)
            else:
                df.columns = df.columns.get_level_values(-1)

        df.columns = [str(c).lower() for c in df.columns]

        missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
        if missing:
            raise ValueError(
                f"Downloaded data for {ticker!r} is missing required columns: {missing}"
            )
        df = df[REQUIRED_COLUMNS]

        if not isinstance(df.index, pd.DatetimeIndex):
            df.index = pd.to_datetime(df.index)
        if df.index.tz is not None:
            df.index = df.index.tz_localize(None)
        df.index.name = "date"

        df = df.dropna(how="all")
        df = df.sort_index()
        df = df.astype(float)

        return df

    @staticmethod
    def _iso_date(value: str, name: str) -> str:
        """Canonical YYYY-MM-DD, so equal dates share a key and compare as text."""
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            raise ValueError(f"{name}={value!r} is not a date in YYYY-MM-DD form") from None

    def get_ohlcv(
        self,
        ticker: str,
        start: str,
        end: str | None = None,
        interval: str = "1d",
    ) -> pd.DataFrame:
        """Return an OHLCV DataFrame for ``ticker``, using an on-disk parquet cache.

        See class docstring for the caching behavior in detail: a cache hit
        avoids calling the downloader entirely.

        Raises ``ValueError`` for an unsupported interval, a malformed ticker or
        date, or data that fails :func:`validate_ohlcv`.
        """
        if interval not in SUPPORTED_INTERVALS:
            raise ValueError(
                f"interval={interval!r} is not supported; use one of {SUPPORTED_INTERVALS}"
            )
        ticker = ticker.strip().upper()
        if not _TICKER_PATTERN.fullmatch(ticker):
            raise ValueError(f"{ticker!r} is not a valid ticker symbol")
        start = self._iso_date(start, "start")
        if end is not None:
            end = self._iso_date(end, "end")
            if end <= start:
                raise ValueError(f"end={end} must be after start={start}")

        cache_path = self._cache_path(ticker, start, end, interval)

        if cache_path.exists():
            cached = pd.read_parquet(cache_path)
            validate_ohlcv(cached, f"Cached data for {ticker} ({cache_path.name})")
            return cached

        raw = self._downloader(
            ticker,
            start=start,
            end=end,
            interval=interval,
            progress=False,
            auto_adjust=True,
        )

        if raw is None or len(raw) == 0:
            raise ValueError(
                f"No data returned for ticker={ticker!r}, start={start!r}, "
                f"end={end!r}, interval={interval!r}"
            )

        normalized = self._normalize(raw, ticker)
        normalized = normalized[normalized.index < pd.Timestamp(self._today())]

        if normalized.empty:
            raise ValueError(
                f"No usable data after normalization for ticker={ticker!r}, "
                f"start={start!r}, end={end!r}, interval={interval!r}"
            )

        validate_ohlcv(normalized, f"Downloaded data for {ticker}")

        self.cache_dir.mkdir(parents=True, exist_ok=True)
        normalized.to_parquet(cache_path)

        return normalized
