"""Shared test setup: the decision audit log (bestbot_core/decisions.py) writes to a temporary folder in tests."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(autouse=True)
def decision_log_in_tmp(tmp_path, monkeypatch):
    from bestbot_core import decisions
    monkeypatch.setattr(decisions, "DIR", tmp_path / "decisions")
