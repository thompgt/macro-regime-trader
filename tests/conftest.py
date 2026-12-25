from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    """No test downloads rates or writes to the real trial log."""
    monkeypatch.setenv("MRT_HISTORICAL_RATES", "false")
    monkeypatch.setenv("MRT_TRIAL_LOG_PATH", str(tmp_path / "trials.jsonl"))
