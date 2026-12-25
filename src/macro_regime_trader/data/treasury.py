"""US Treasury daily yields, as the cash rate and the slope of the yield curve.

Taken from the Treasury's own daily par yield curve files, which need no key.
Each day's curve is published that evening, so a bar may only use the curve of
an earlier day: see :func:`attach_treasury`.
"""

from __future__ import annotations

import io
import os
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from macro_regime_trader.config import Settings
from macro_regime_trader.data.yfinance_provider import market_today
from macro_regime_trader.logging_config import get_logger

logger = get_logger("data.treasury")

FIRST_YEAR = 1990
# A curve older than this is a gap in the data, not a holiday.
_MAX_AGE = pd.Timedelta(days=10)
# The curve counts as inverted when its average slope over a quarter is negative,
# and as recently inverted for a year after that.
_SLOPE_DAYS = 63
_RECENT_DAYS = 252
_HISTORY = timedelta(days=500)
_URL = (
    "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
    "daily-treasury-rates.csv/{year}/all?type=daily_treasury_yield_curve"
    "&field_tdr_date_value={year}&page&_format=csv"
)


def _download(year: int) -> str:
    request = urllib.request.Request(_URL.format(year=year), headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8")


def _parse(text: str) -> pd.DataFrame:
    raw = pd.read_csv(io.StringIO(text))
    frame = pd.DataFrame(
        {
            "three_month": pd.to_numeric(raw["3 Mo"], errors="coerce") / 100,
            "ten_year": pd.to_numeric(raw["10 Yr"], errors="coerce") / 100,
        }
    )
    frame.index = pd.DatetimeIndex(pd.to_datetime(raw["Date"], format="%m/%d/%Y"), name="date")
    # A few holidays are listed with no values, or with zeros in every column.
    return frame[frame["ten_year"] > 0].dropna().sort_index()


class TreasuryProvider:
    """Yearly files, cached as parquet. A finished year is fetched once, this year daily.

    If a refresh fails, the newest earlier copy is used and a warning says so.
    """

    def __init__(
        self,
        cache_dir: str | os.PathLike[str],
        downloader: Callable[[int], str] = _download,
        today: Callable[[], date] = market_today,
    ) -> None:
        self.cache_dir = Path(cache_dir)
        self._downloader = downloader
        self._today = today

    def _year(self, year: int) -> pd.DataFrame:
        today = self._today()
        # Late corrections to December are possible in the first days of January.
        finished = today >= date(year + 1, 1, 8)
        name = f"treasury_{year}" + ("" if finished else f"-asof-{today}")
        path = self.cache_dir / f"{name}.parquet"
        if path.exists():
            return pd.read_parquet(path)
        try:
            frame = _parse(self._downloader(year))
        except Exception as exc:
            older = sorted(self.cache_dir.glob(f"treasury_{year}-asof-*.parquet"))
            if older:
                logger.warning("Treasury refresh failed (%s); using %s", exc, older[-1].name)
                return pd.read_parquet(older[-1])
            raise ValueError(
                f"Could not download {year} Treasury yields ({exc}). "
                "Set MRT_HISTORICAL_RATES=false to use fixed rates instead."
            ) from exc
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        frame.to_parquet(path)
        return frame

    def get_yields(self, start: date, end: date) -> pd.DataFrame:
        """Columns ``three_month`` and ``ten_year``, as fractions, by publication date."""
        years = range(max(start.year, FIRST_YEAR), end.year + 1)
        with ThreadPoolExecutor(max_workers=4) as pool:
            frames = list(pool.map(self._year, years))
        if not frames:
            return pd.DataFrame(columns=["three_month", "ten_year"], index=pd.DatetimeIndex([]))
        return pd.concat(frames).sort_index()


def attach_treasury(ohlcv: pd.DataFrame, provider: TreasuryProvider) -> pd.DataFrame:
    """Add ``cash_rate`` (3-month yield) and ``curve_inverted`` (1.0 if it recently was).

    The slope is the 10-year yield minus the 3-month yield.

    Each bar gets the latest curve from a day *before* it, never its own. Bars
    with none, such as those before 1990, are left empty.
    """
    first, last = ohlcv.index[0], ohlcv.index[-1]
    yields = provider.get_yields((first - _HISTORY).date(), last.date())
    out = ohlcv.copy()
    if yields.empty:
        return out.assign(cash_rate=float("nan"), curve_inverted=float("nan"))
    slope = (yields["ten_year"] - yields["three_month"]).rolling(_SLOPE_DAYS).mean()
    yields["inverted"] = (slope < 0).astype(float).rolling(_RECENT_DAYS, min_periods=1).max()
    known = pd.merge_asof(
        pd.DataFrame({"date": pd.DatetimeIndex(ohlcv.index).as_unit("ns")}),
        yields.set_index(pd.DatetimeIndex(yields.index, name="date").as_unit("ns")).reset_index(),
        on="date",
        allow_exact_matches=False,
        tolerance=_MAX_AGE,
    )
    out["cash_rate"] = known["three_month"].to_numpy()
    out["curve_inverted"] = known["inverted"].to_numpy()
    return out


def cash_rates(ohlcv: pd.DataFrame, settings: Settings) -> pd.Series:
    """The annual rate cash earns on each bar: ``cash_rate``, or the fixed setting without it."""
    fixed = pd.Series(settings.cash_yield_rate, index=ohlcv.index, name="cash_rate", dtype=float)
    if "cash_rate" not in ohlcv.columns:
        return fixed
    missing = ohlcv["cash_rate"].isna()
    if missing.any():
        logger.warning(
            "No Treasury yield for %d of %d bars; using the fixed %.1f%% there",
            int(missing.sum()),
            len(ohlcv),
            settings.cash_yield_rate * 100,
        )
    return ohlcv["cash_rate"].astype(float).fillna(fixed)
