"""Keeps research honest: a locked holdout and a log of every configuration tried.

Try enough settings on one history and some will look good by luck. The log
records how many were tried, so a good result can be judged against that number.
The holdout is a set of tickers no setting has been chosen on; looking at them
is refused unless a reason is given, and that is logged too.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from macro_regime_trader.config import Settings

# Say where files go and what is logged, not how the strategy behaves.
_NOT_STRATEGY = {
    "data_cache_dir",
    "log_level",
    "lock_file_path",
    "trial_log_path",
    "holdout_tickers",
    "starting_balance",
}


def check_holdout(ticker: str, settings: Settings, reason: str | None = None) -> bool:
    """Whether ``ticker`` is held out. Raises ``ValueError`` if it is and no reason is given."""
    held_out = ticker.strip().upper() in settings.holdout_tickers
    if held_out and not (reason and reason.strip()):
        raise ValueError(
            f"{ticker.strip().upper()} is in the locked holdout. Once you have looked at it, it "
            "can no longer test a strategy fairly. When a candidate is final, run "
            '`mrt backtest --open-holdout "<which candidate, and why>"`.'
        )
    return held_out


def strategy_settings(settings: Settings) -> dict[str, object]:
    return {k: v for k, v in settings.model_dump().items() if k not in _NOT_STRATEGY}


def changed_settings(recorded: dict[str, object]) -> dict[str, object]:
    """The recorded settings that differ from today's defaults, ignoring the environment."""
    fields = Settings.model_fields
    return {k: v for k, v in recorded.items() if k not in fields or fields[k].default != v}


def data_fingerprint(ohlcv: pd.DataFrame) -> str:
    """Changes when any price, rate or date does."""
    hashes = pd.util.hash_pandas_object(ohlcv, index=True).to_numpy()
    return hashlib.sha256(hashes.tobytes()).hexdigest()[:12]


def _code_version() -> str | None:
    def git(*args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=Path(__file__).parent, capture_output=True, text=True, check=True
        ).stdout.strip()

    try:
        return git("rev-parse", "--short", "HEAD") + (
            "-modified" if git("status", "--porcelain", "--untracked-files=no", ".") else ""
        )
    except (OSError, subprocess.CalledProcessError):
        return None


def record_trial(
    settings: Settings,
    *,
    ticker: str,
    mode: str,
    ohlcv: pd.DataFrame,
    curves: dict[str, pd.Series],
    metrics: dict[str, dict[str, float]],
    holdout_reason: str | None = None,
) -> None:
    """Append one evaluation to the log, unless the same one is already there."""
    index = curves["strategy"].index
    trial = {
        "ticker": ticker.strip().upper(),
        "mode": mode,
        "start": str(index[0].date()),
        "end": str(index[-1].date()),
        "data": data_fingerprint(ohlcv),
        "code": _code_version(),
        "settings": strategy_settings(settings),
        "holdout_reason": holdout_reason,
        "metrics": {
            name: {key: round(value, 6) for key, value in row.items()}
            for name, row in metrics.items()
        },
    }
    if any({k: v for k, v in old.items() if k != "at"} == trial for old in read_trials(settings)):
        return
    path = Path(settings.trial_log_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as log:
        log.write(
            json.dumps({"at": datetime.now(UTC).isoformat(timespec="seconds"), **trial}) + "\n"
        )


def read_trials(settings: Settings) -> list[dict]:
    path = Path(settings.trial_log_path)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def count_configurations(trials: list[dict]) -> int:
    # A setting added after a trial was logged is missing from it, not different.
    return len({json.dumps(changed_settings(t["settings"]), sort_keys=True) for t in trials})
