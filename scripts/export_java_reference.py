"""Write the reference files that the Java engine's tests must reproduce.

    python scripts/export_java_reference.py

The Python engine is the reference: change a rule here first, rerun this, then
change Java until its tests pass again. Prices are generated, because market
data must not be committed to a public repository.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from macro_regime_trader.config import Settings
from macro_regime_trader.core.indicators import realized_volatility

REFERENCE_DIR = Path(__file__).parents[1] / "java/engine/src/test/resources/reference"
VOLATILITY_FILE = REFERENCE_DIR / "realized_volatility.csv"

# The shipped defaults, whatever this machine's environment says.
WINDOW = Settings.model_fields["realized_vol_window"].default
DAYS_PER_YEAR = Settings.model_fields["trading_days_per_year"].default


def price_paths() -> dict[str, np.ndarray]:
    rng = np.random.default_rng(20261225)
    calm = rng.normal(0.0004, 0.008, 300)
    crash = rng.normal(0.0002, 0.012, 300)
    crash[150:160] = -0.09
    # Prices that stop moving right after a shock: volatility must return to exactly zero.
    halted = rng.normal(0.0, 0.01, 120)
    halted[60] = -0.4
    halted[61:] = 0.0
    returns = {"calm": calm, "crash": crash, "halted": halted}
    return {name: 100 * np.exp(np.cumsum(r)) for name, r in returns.items()}


def with_volatility(closes: pd.DataFrame) -> pd.DataFrame:
    """Add ``realized_vol`` to a frame of ``path`` and ``close``."""
    volatility = [
        realized_volatility(close, WINDOW, DAYS_PER_YEAR)
        for _, close in closes.groupby("path", sort=False)["close"]
    ]
    return closes.assign(realized_vol=pd.concat(volatility))


def main() -> None:
    closes = pd.concat(
        [pd.DataFrame({"path": name, "close": path}) for name, path in price_paths().items()],
        ignore_index=True,
    )
    REFERENCE_DIR.mkdir(parents=True, exist_ok=True)
    with_volatility(closes).to_csv(VOLATILITY_FILE, index=False, lineterminator="\n")
    print(f"Wrote {len(closes)} rows to {VOLATILITY_FILE}")


if __name__ == "__main__":
    main()
