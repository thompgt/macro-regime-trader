"""The committed Java reference files must match what the Python engine does today."""

from __future__ import annotations

import runpy
from pathlib import Path

import pandas as pd

EXPORTER = runpy.run_path(
    str(Path(__file__).parents[1] / "scripts" / "export_java_reference.py"), run_name="exporter"
)


def test_realized_volatility_reference_is_current():
    # Starts from the committed prices, since NumPy may change its random streams.
    committed = pd.read_csv(EXPORTER["VOLATILITY_FILE"], float_precision="round_trip")
    current = EXPORTER["with_volatility"](committed[["path", "close"]])
    pd.testing.assert_frame_equal(
        current, committed, check_exact=False, rtol=1e-10, atol=0, obj="run the exporter again"
    )
