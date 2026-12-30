"""The committed Java reference files must match what the Python engine does today."""

from __future__ import annotations

import io
import runpy
from pathlib import Path

import pandas as pd
import pytest

EXPORTER = runpy.run_path(
    str(Path(__file__).parents[1] / "scripts" / "export_java_reference.py"), run_name="exporter"
)
SCENARIOS = EXPORTER["SCENARIOS"]


def _read(scenario: str, name: str, **options) -> pd.DataFrame:
    path = EXPORTER["REFERENCE_DIR"] / scenario / f"{name}.csv"
    return pd.read_csv(path, float_precision="round_trip", **options)


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_reference_is_current(scenario):
    settings = SCENARIOS[scenario]
    # Starts from the committed prices, since NumPy may change its random streams.
    committed = _read(scenario, "stages", index_col="date", parse_dates=True)
    saved = _read(scenario, "settings", index_col="setting", dtype=str)["value"]
    start = pd.Timestamp(saved["evaluation_start"])

    curves = EXPORTER["report_curves"](committed, settings, start)
    current = EXPORTER["stages"](committed, settings, curves)
    # Through CSV, so that missing regimes read back the same way on both sides.
    current = pd.read_csv(
        io.StringIO(current.to_csv()),
        float_precision="round_trip",
        index_col="date",
        parse_dates=True,
    )

    close_enough = {"check_exact": False, "rtol": 1e-10, "atol": 0}
    pd.testing.assert_frame_equal(current, committed, **close_enough)
    pd.testing.assert_frame_equal(
        EXPORTER["metrics"](committed, settings, curves),
        _read(scenario, "metrics"),
        check_exact=False,
        rtol=0,
        atol=1e-10,
    )
    assert EXPORTER["exported_settings"](settings, start).astype(str).to_dict() == saved.to_dict()


def test_reference_covers_every_regime_and_kind_of_fill():
    frames = [_read(scenario, "stages") for scenario in SCENARIOS]
    everything = pd.concat(frames)
    assert set(everything["regime"].dropna()) == {
        "sustained_bull",
        "volatile_distribution",
        "structural_bear",
        "compressed_liquidity",
    }
    assert set(everything["side"]) == {"buy", "sell", "hold", "stop_loss"}
    assert everything["equity"].min() < 0, "no scenario wipes out the account"
